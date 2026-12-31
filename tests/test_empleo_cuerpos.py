"""Páginas por oposición: fuentes, sin plazos calculados y enlaces."""

import json
import pathlib
import re
import unittest

import empleo_cuerpos

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestCurated(unittest.TestCase):
    def setUp(self):
        self.datos = empleo_cuerpos.cargar()

    def test_tres_cuerpos_pedidos(self):
        self.assertEqual(
            [c["slug"] for c in self.datos["cuerpos"]],
            ["policia-nacional", "guardia-civil", "agentes-hacienda-publica"],
        )

    def test_cada_cifra_curada_tiene_fuente_boe(self):
        for c in self.datos["cuerpos"]:
            for p in c["plazas"]:
                self.assertRegex(p["fuente"], r"^BOE-A-\d{4}-\d+$", p["etiqueta"])
                self.assertTrue(p["donde"])
            for grupo in ("requisitos", "que_es"):
                for item in c[grupo]:
                    self.assertRegex(item["fuente"], r"^BOE-A-\d{4}-\d+$")

    def test_no_se_calculan_fechas(self):
        fuente = (ROOT / "empleo_cuerpos.py").read_text(encoding="utf-8")
        for prohibido in ("timedelta", "date.today", "import datetime", "plazo_literal", "dias_restantes"):
            self.assertNotIn(prohibido, fuente)
        curated = (ROOT / "curated" / "empleo_cuerpos.json").read_text(encoding="utf-8")
        self.assertNotRegex(curated, r"(?i)bolet[ií]n")
        self.assertNotRegex(fuente, r"(?i)bolet[ií]n")


class TestPaginas(unittest.TestCase):
    def test_paginas_generadas_si_existen(self):
        faltan = [s for s in empleo_cuerpos.rutas() if not (ROOT / s / "index.html").exists()]
        if faltan:
            self.skipTest("sitio no generado: " + ", ".join(faltan))
        for ruta in empleo_cuerpos.rutas():
            html = (ROOT / ruta / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'rel="canonical" href="https://terceracamara.es/{ruta}"', html)
            self.assertIn('content="index, follow"', html)
            cuerpo = html.split('class="em-cuerpo"', 1)[1].split("Fuente: disposiciones", 1)[0]
            # Toda cifra visible del contenido propio lleva data-fuente BOE.
            sin_marcas = re.sub(r'<span class="em-cifra" data-fuente="BOE-A-\d{4}-\d+">.*?</span>', "", cuerpo)
            sin_marcas = re.sub(r"BOE-A-\d{4}-\d+", "", sin_marcas)
            sin_marcas = re.sub(r"<[^>]+>", " ", sin_marcas)
            # Años de normas y fechas de publicación no son cifras de plazas o sueldo.
            sin_marcas = re.sub(r"\b\d{1,2} de [a-záéíóú]+ de \d{4}", " ", sin_marcas, flags=re.I)
            sin_marcas = re.sub(r"\b\d+(?:/\d+){2,}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+/\d{4}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+/\d+\b", " ", sin_marcas)
            sin_marcas = re.sub(r"(?i)art[ií]culo\s+\d+", " ", sin_marcas)
            sin_marcas = re.sub(r"(?i)bases?\s+[\d.]+", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+(?:\.\d+)+\.?\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b(?:19|20)\d{2}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\bA2\b", " ", sin_marcas)
            sin_marcas = re.sub(r"(?i)apartado\s+\d+", " ", sin_marcas)
            sin_marcas = re.sub(r"\bC1\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b1 de enero\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+(?:/\d+){2,}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d{1,2} de [a-záéíóú]+", " ", sin_marcas, flags=re.I)
            sobran = re.findall(r"\d[\d.]*(?:,\d+)?", sin_marcas)
            self.assertEqual(sobran, [], ruta)

    def test_sitemap_y_hub(self):
        sm = ROOT / "sitemap-prioritario.xml"
        hub = ROOT / "empleo" / "index.html"
        if not sm.exists() or not hub.exists():
            self.skipTest("sitio no generado")
        texto = sm.read_text(encoding="utf-8")
        hub_txt = hub.read_text(encoding="utf-8")
        for ruta in empleo_cuerpos.rutas():
            self.assertIn(f"https://terceracamara.es/{ruta}", texto)
            slug = ruta.split("/")[1]
            self.assertIn(f'href="{slug}/"', hub_txt)


if __name__ == "__main__":
    unittest.main()
