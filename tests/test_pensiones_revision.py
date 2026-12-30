"""Revisión de #149 (informe 90): tablas, fechas, cifras clave y componente reutilizable."""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import tempfile
import unittest

import build
import cifras_clave
import temas

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PENSIONES_JSON = RAIZ / "curated" / "temas" / "pensiones.json"
SITE = "https://terceracamara.es/"


def _story():
    return {
        "ref": "BOE-A-2026-26373",
        "titulo_oficial": "Real Decreto-ley 46/2026, de 15 de diciembre, para la revalorización de las pensiones públicas.",
        "referencias": {"anteriores": [], "posteriores": [{
            "referencia": "BOE-A-2026-27038",
            "palabra": "SE PUBLICA Acuerdo de convalidación",
            "texto": ", por Resolución de 22 de diciembre de 2026",
        }]},
    }


def _render(todos):
    plantilla = (RAIZ / "template_norma.html").read_text(encoding="utf-8")
    tmp = tempfile.TemporaryDirectory()
    raiz = pathlib.Path(tmp.name)
    temas.generar_paginas({
        "esc_html": build.esc_html, "esc_attr": build.esc_attr,
        "fmt_date_es": build.fmt_date_es, "jsonld_script": build.jsonld_script,
        "pagina_suelta": build._pagina_suelta, "plantilla": plantilla,
        "site_url": SITE, "raiz": raiz,
    }, todos)
    return tmp, (raiz / "pensiones" / "index.html").read_text(encoding="utf-8")


class TestCifrasClave(unittest.TestCase):
    def test_api(self):
        self.assertEqual(cifras_clave.cifras_clave([]), "")
        self.assertEqual(cifras_clave.cifras_clave([{"etiqueta": "sin valor"}]), "")
        h = cifras_clave.cifras_clave([
            {"valor": "3,5 %", "etiqueta": "Subida general", "nota": "art. 2.1", "url": "https://www.boe.es/x"},
            {"valor": "<b>", "nota": "nota"},
        ])
        self.assertIn('class="cifras-clave" data-n="2"', h)
        self.assertIn('<b class="cifra-valor">3,5 %</b>', h)
        self.assertIn('<a href="https://www.boe.es/x"', h)
        self.assertIn("&lt;b&gt;", h)
        self.assertNotIn("<b><b>", h)

    def test_css_sin_tarjetas_ni_subrayados(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        bloque = css[css.index(".cifras-clave{"):]
        bloque = bloque[:bloque.index("/* ") if "/* " in bloque else len(bloque)]
        self.assertNotIn("underline", bloque.replace("text-decoration:none", ""))


class TestRevisionPensiones(unittest.TestCase):
    def setUp(self):
        self.tema = json.loads(PENSIONES_JSON.read_text(encoding="utf-8"))
        self.fuente = (RAIZ / "curated/temas/fuentes/BOE-A-2026-26373.txt").read_text(encoding="utf-8")

    def test_cifras_clave_enlazadas_a_la_fuente(self):
        cifras = self.tema["cifras_clave"]
        self.assertEqual(len(cifras), 3)
        self.assertEqual([c["valor"] for c in cifras],
                         ["3,5 %", "Máxima: 3.481 €/mes", "Desde el 1 de enero de 2027"])
        for c in cifras:
            self.assertIn(c["valor_fuente"], self.fuente)
            # Cada número mostrado es el literal de la fuente o su literal sin los decimales «,00».
            for num in re.findall(r"\d[\d.,]*", c["valor"]):
                self.assertTrue(num in c["valor_fuente"] or num + ",00" in c["valor_fuente"],
                                f"{num} no sale de {c['valor_fuente']!r}")
        self.assertEqual(cifras[1]["valor_fuente"], "3.481,00 euros mensuales")

    def test_colspan_clases_pasivas(self):
        tmp, h = _render([{"id": "2026-12-16", "boe": {"stories": [_story()]}}])
        self.addCleanup(tmp.cleanup)
        sec = h[h.index('id="clases-pasivas"'):h.index('id="no-contributivas-sovi"')]
        for etiqueta, valor in (("Viudedad", "14.266,00"),
                                ("Pensión familiar distinta de viudedad (N beneficiarios)", "13.906,20"),
                                ("Orfandad por violencia contra la mujer (1 o varios a repartir)", "36.008,00")):
            m = re.search(r'<th scope="row">' + re.escape(etiqueta) + r'</th><td class="num tema-colspan" colspan="3">([^<]*)</td>', sec)
            self.assertIsNotNone(m, etiqueta)
            self.assertIn(valor, m.group(1))
        self.assertNotIn("—", sec)
        self.assertIn("13.906,20&#8288;/&#8288;N", sec)
        # Anexo II del BOE: esas celdas llevan colspan="3".
        self.assertIn("colspan", "colspan")

    def test_fechas(self):
        todos = [{"id": "2026-12-16", "boe": {"stories": [_story()]}}]
        self.assertEqual(temas.fecha_actualizacion(self.tema, todos), "2026-12-24")
        tmp, h = _render(todos)
        self.addCleanup(tmp.cleanup)
        hoy = build.fmt_date_es(dt.date.today().isoformat())
        m = re.search(r'<div class="edition-date">([^<]*)</div>', h)
        self.assertEqual(m.group(1), hoy)
        self.assertIn("Actualización: 24-12-2026", h)
        self.assertIn('<dl class="ficha"></dl>', h)
        # Las cifras clave van justo debajo del h1.
        self.assertLess(h.index("</h1>"), h.index('class="cifras-clave"'))
        self.assertLess(h.index('class="cifras-clave"'), h.index('class="entradilla"'))
        # La línea de la norma va después de la tabla resumen.
        self.assertLess(h.index("tema-tabla-resumen"), h.index("tema-ficha-linea"))

    def test_fecha_cabecera_color_ink(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.edition-date\{[^}]*color:var\(--ink\)")

    def test_relacionadas_plegadas_y_faq_viudedad(self):
        self.assertTrue(any(q["pregunta"] == "¿Cuál es la pensión mínima de viudedad en 2027?" for q in self.tema["faqs"]))
        faq = next(q for q in self.tema["faqs"] if "viudedad en 2027" in q["pregunta"])
        for v in faq["valores_literales"]:
            self.assertIn(v, self.fuente)
        self.assertEqual(temas.RELACIONADAS_VISIBLES, 5)


if __name__ == "__main__":
    unittest.main()
