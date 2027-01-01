"""Pruebas deterministas de la portada «Sala y diario» (fase 3)."""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

from bs4 import BeautifulSoup

import portada_sd

RAIZ = pathlib.Path(__file__).resolve().parent.parent


class PortadaSalaYDiario(unittest.TestCase):
    def test_plantilla_tiene_estructura_sala_y_diario_y_seo(self):
        tpl = (RAIZ / "template.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(tpl, "html.parser")
        clases = soup.body.get("class", [])
        self.assertIn("portada", clases)
        self.assertIn("sd-portada", clases)
        self.assertNotIn("fonts.googleapis.com", tpl)
        self.assertIsNotNone(soup.select_one('link[rel="canonical"][href="https://terceracamara.es/"]'))
        self.assertIsNotNone(soup.select_one('meta[name="google-site-verification"]'))
        for marcador in (
            "__SSR_JSONLD__",
            "__SSR_SD_CABECERA__",
            "__SSR_SD_SALA__",
            "__SSR_SD_LECTOR__",
            "__SSR_SD_FRANJA__",
            "__SSR_SD_BOE__",
            "__SSR_SD_CORTES__",
            "__SSR_PIE_MATERIAS__",
            "__SSR_SD_TABBAR__",
        ):
            self.assertIn(marcador, tpl)

    def test_hemiciclo_nota_ilustrativa_y_modo_oscuro_sin_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "parlamento.json").write_text(
                json.dumps({"diputados": [{"n": "Diputado A", "s": "dip-a", "g": "PP", "c": "28", "iv": 5}]}),
                encoding="utf-8",
            )
            (d / "hemiciclo.svg").write_text(
                '<svg class="hemiciclo" viewBox="0 0 720 386"><circle class="escano" cx="10" cy="10" r="5"/></svg>',
                encoding="utf-8",
            )
            sala = portada_sd.render_sala_sd(d)
        self.assertIn("sd-hemi-svg", sala)
        self.assertIn("ilustrativa", sala.lower())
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
