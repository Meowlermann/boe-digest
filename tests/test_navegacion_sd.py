"""Pruebas deterministas de la fase 2 del rediseño «Sala y diario»:
cabecera, navegación, barra inferior móvil y pie (navegacion_sd.py)."""
import pathlib
import re
import unittest

import navegacion_sd as nav

RAIZ = pathlib.Path(__file__).resolve().parent.parent


class CabeceraPieNavegacion(unittest.TestCase):
    def test_cabecera_enlaces_reales_y_sin_botones_de_seccion(self):
        html = nav.render_cabecera_sd("portada")
        self.assertIn('id="sd-marca"', html)
        self.assertIn('href="#sd-marca"', html)
        self.assertIn('href="#sd-lupa"', html)
        self.assertIn('href="#sd-info"', html)
        for _clave, href, texto, icono in nav.SECCIONES_CABECERA:
            self.assertIn(f'href="{href}"', html)
            self.assertIn(f">{texto}<", html)
            if icono:
                self.assertIn(f'href="#{icono}"', html)
        self.assertNotIn("<button", html)
        self.assertIn('<a class="sd-util-buscar" href="/buscar/"', html)
        self.assertIn('<a class="sd-util-info" href="/aviso-legal.html"', html)

    def test_activa_en_html_inicial_sin_js(self):
        for clave in ("portada", "hemiciclo", "votaciones", "boe", "empleo"):
            html = nav.render_cabecera_sd(clave)
            self.assertEqual(html.count('aria-current="page"'), 1, clave)
        barra = nav.render_barra_movil_sd("empleo")
        self.assertEqual(barra.count('aria-current="page"'), 1)
        self.assertIn('href="/empleo/" aria-current="page"', barra)

    def test_seccion_activa_de_rutas(self):
        self.assertEqual(nav.seccion_activa_de("/"), "portada")
        self.assertEqual(nav.seccion_activa_de("/diputados/provincia-madrid.html"), "hemiciclo")
        self.assertEqual(nav.seccion_activa_de("/votaciones/"), "votaciones")
        self.assertEqual(nav.seccion_activa_de("/normas/BOE-A-2026-26373.html"), "boe")
        self.assertEqual(nav.seccion_activa_de("/empleo/policia-nacional/"), "empleo")
        self.assertEqual(nav.seccion_activa_de("/buscar/"), "buscar")
        self.assertEqual(nav.seccion_activa_de("/mapa/"), "mas")

    def test_pie_conserva_todos_los_destinos_y_avisos(self):
        html = nav.render_pie_sd()
        self.assertIn("Titulares y entradillas redactados con IA", html)
        self.assertIn("https://www.boe.es", html)
        self.assertIn("https://www.congreso.es", html)
        for href, _txt in nav.ENLACES_PIE_SECCIONES + nav.ENLACES_PIE_LEGALES:
            self.assertIn(f'href="{href}"', html)
        # Enlaces internos en la misma pestaña (sin target="_blank")
        self.assertNotIn('target="_blank"', html)

    def test_marca_svg_standalone_optimizado(self):
        svg = (RAIZ / "assets" / "marca-sd.svg").read_text(encoding="utf-8")
        self.assertIn('viewBox="0 0 46 42"', svg)
        self.assertIn("#F3501D", svg)
        self.assertLess(len(svg), 400)


if __name__ == "__main__":
    unittest.main()
