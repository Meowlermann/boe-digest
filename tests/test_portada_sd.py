"""Pruebas deterministas de la portada «Sala y diario» (fase 3)."""

from __future__ import annotations

import pathlib
import unittest

from bs4 import BeautifulSoup

import portada_sd

RAIZ = pathlib.Path(__file__).resolve().parent.parent


class PortadaSalaYDiario(unittest.TestCase):
    def test_index_html_tiene_estructura_sala_y_diario_y_seo(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        self.assertIn("sd-portada", soup.body.get("class", []))
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertIsNotNone(soup.select_one('link[rel="canonical"][href="https://terceracamara.es/"]'))
        self.assertIsNotNone(soup.select_one('meta[name="google-site-verification"]'))
        self.assertIsNotNone(soup.select_one('script[type="application/ld+json"]'))
        self.assertIsNotNone(soup.select_one("section.sd-sala-panel svg.sd-hemi-svg"))
        self.assertIsNotNone(soup.select_one("section.sd-lector-panel"))
        self.assertIsNotNone(soup.select_one("nav.sd-franja-edicion"))
        self.assertIsNotNone(soup.select_one("section.sd-boe-col"))
        self.assertIsNotNone(soup.select_one("aside.sd-cortes-rail"))
        self.assertIsNotNone(soup.select_one("aside.sd-dossier"))
        self.assertIsNotNone(soup.select_one("#destacados"))
        self.assertIsNotNone(soup.select_one('form[action="/buscar/"] input[name="q"]'))

    def test_hemiciclo_nota_ilustrativa_y_modo_oscuro_sin_filter(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        self.assertIn("ilustrativa", html.lower())
        css = (RAIZ / "assets" / "sala-y-diario.css").read_text(encoding="utf-8")
        self.assertNotIn("filter:", css)

    def test_lector_y_boe_no_duplican_piezas(self):
        dia = {
            "id": "2026-12-31",
            "boe": {
                "numero": "324",
                "stories": [
                    {"id": f"BOE-A-2026-{28000+i}", "boe_id": f"BOE-A-2026-{28000+i}",
                     "cat": "laboral" if i % 2 == 0 else "fiscal",
                     "headline": f"Disposición real número {i}", "what": f"Resumen {i}"}
                    for i in range(8)
                ],
            },
        }
        lector, mostradas = portada_sd.render_lector_sd(dia, "ediciones/2026-12-31.html", "31 DE DICIEMBRE DE 2026")
        boe = portada_sd.render_boe_detalle_sd(dia, "ediciones/2026-12-31.html", "31 de diciembre de 2026", mostradas)
        s_lec = BeautifulSoup(lector, "html.parser")
        s_boe = BeautifulSoup(boe, "html.parser")
        hrefs_lec = {a["href"] for a in s_lec.select("article a[href^='/normas/']")}
        hrefs_boe = {a["href"] for a in s_boe.select("article a[href^='/normas/']")}
        self.assertEqual(len(hrefs_lec), 3)
        self.assertTrue(hrefs_lec.isdisjoint(hrefs_boe))

    def test_filtros_solo_usan_categorias_presentes(self):
        dia = {
            "id": "2026-12-31",
            "boe": {
                "stories": [
                    {"boe_id": "BOE-A-2026-1", "cat": "laboral", "headline": "A"},
                    {"boe_id": "BOE-A-2026-2", "cat": "fiscal", "headline": "B"},
                ],
            },
        }
        boe = portada_sd.render_boe_detalle_sd(dia, "ediciones/2026-12-31.html", "31 de diciembre de 2026", set())
        self.assertIn("#cat-laboral", boe)
        self.assertIn("#cat-fiscal", boe)
        self.assertNotIn("#cat-vivienda", boe)


if __name__ == "__main__":
    unittest.main()
