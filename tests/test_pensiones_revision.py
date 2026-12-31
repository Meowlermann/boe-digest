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
        self.assertIn('<b class="cifra-valor">3,5&nbsp;%</b>', h)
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
                         ["3,5 %", "3.481 €", "1 ene. 2027"])
        for c in cifras:
            self.assertIn(c["valor_fuente"], self.fuente)
            # Cada número mostrado es el literal de la fuente o su literal sin los decimales «,00».
            for num in re.findall(r"\d[\d.,]*", c["valor"]):
                self.assertTrue(num in c["valor_fuente"] or num + ",00" in c["valor_fuente"],
                                f"{num} no sale de {c['valor_fuente']!r}")
        self.assertEqual([c["etiqueta"] for c in cifras], ["subida general", "pensión máxima al mes", "desde"])
        self.assertEqual(cifras[1]["valor_fuente"], "3.481,00 euros mensuales")
        self.assertEqual(cifras[2]["valor_fuente"], "1 de enero de 2027")
        self.assertIn("1 de enero de 2027", self.fuente)

    def test_minitabla_clases_pasivas(self):
        tmp, h = _render([{"id": "2026-12-16", "boe": {"stories": [_story()]}}])
        self.addCleanup(tmp.cleanup)
        sec = h[h.index('id="clases-pasivas"'):h.index('id="no-contributivas-sovi"')]
        tablas = re.findall(r"<table[^>]*>(.*?)</table>", sec, re.S)
        self.assertEqual(len(tablas), 2)
        primera, mini = tablas
        self.assertEqual(re.findall(r'<th scope="row">(.*?)</th>', primera), ["Jubilación o retiro"])
        self.assertEqual(len(re.findall(r'<th scope="col">', primera)), 4)
        self.assertEqual(re.findall(r'<th scope="col">(.*?)</th>', mini), ["Clase de pensión", "Importe anual"])
        nota = '<p class="tema-tabla-nota">Importe único, el mismo en cualquier situación familiar (Anexo II)</p>'
        self.assertIn(nota, sec)
        self.assertLess(sec.index(nota), sec.index("<table", sec.index("</table>")))
        anexo = self.fuente[self.fuente.index("Pensión de jubilación o retiro."):]
        anexo = anexo[:anexo.index("[/TABLE]")]
        for etiqueta, valor, literal in (
            ("Viudedad", "14.266,00", "Pensión de viudedad. | 14.266,00"),
            ("Pensión familiar distinta de viudedad (N beneficiarios)", "13.906,20&#8288;/&#8288;N", "13.906,20/N"),
            ("Orfandad por violencia contra la mujer (1 o varios a repartir)", "36.008,00", "36.008,00"),
        ):
            self.assertIn(f'<th scope="row">{etiqueta}</th><td class="num">{valor}</td></tr>', mini)
            self.assertIn(literal, anexo)
        self.assertNotIn("colspan", sec)
        self.assertNotIn("—", sec)

    def test_sin_parrafos_repetidos(self):
        tmp, h = _render([{"id": "2026-12-16", "boe": {"stories": [_story()]}}])
        self.addCleanup(tmp.cleanup)
        self.assertIn('<p class="entradilla"></p>', h)
        self.assertNotIn('class="tema-resumen"', h)

    def test_orden_relacionadas(self):
        def dia(fecha, ref, titulo):
            return {"id": fecha, "boe": {"stories": [{"ref": ref, "titulo_oficial": titulo}]}}
        principal = {"id": "2026-12-16", "boe": {"stories": [_story()]}}
        todos = [
            principal,
            dia("2026-09-25", "BOE-A-2026-19849", "Real Decreto sobre Clases Pasivas."),
            dia("2026-03-26", "BOE-A-2026-6977", "Real Decreto sobre limitación de las pensiones públicas."),
            dia("2026-02-04", "BOE-A-2026-2548", "Real Decreto-ley para la revalorización de las pensiones públicas."),
            dia("2026-01-10", "BOE-A-2026-100", "Real Decreto de revalorización de las pensiones."),
            dia("2026-07-30", "BOE-A-2026-16548", "Real Decreto sobre jubilación flexible."),
            dia("2026-05-28", "BOE-A-2026-11474", "Real Decreto sobre jubilación parcial."),
            dia("2026-07-30", "BOE-A-2026-16549", "Real Decreto sobre jubilación demorada."),
        ]
        esperado = ["BOE-A-2026-27038", "BOE-A-2026-6977", "BOE-A-2026-2548", "BOE-A-2026-100",
                    "BOE-A-2026-16549", "BOE-A-2026-16548", "BOE-A-2026-11474", "BOE-A-2026-19849"]
        for datos in (todos, list(reversed(todos))):
            orden = temas.ordenar_relacionadas(self.tema, temas.normas_relacionadas(self.tema, datos))
            self.assertEqual([r["ref"] for r in orden], esperado)
            self.assertNotIn("BOE-A-2026-26373", [r["ref"] for r in orden])
        html = temas.render_cuerpo(self.tema, todos)
        sec = html[html.index('id="normas-relacionadas"'):]
        sec = sec[:sec.index("</section>")]
        visible, resto = sec.split('<details class="tema-rel-mas">')
        self.assertEqual(re.findall(r'BOE-A-[0-9-]+', visible)[::2], esperado[:5])
        self.assertNotIn("BOE-A-2026-26373", sec)
        self.assertNotIn("BOE-A-2026-19849", visible)
        self.assertIn("BOE-A-2026-19849", resto)
        self.assertEqual(re.findall(r'href="/normas/(BOE-A-[0-9-]+).html"', resto), esperado[5:])

    def test_fechas(self):
        todos = [{"id": "2026-12-16", "boe": {"stories": [_story()]}}]
        self.assertEqual(temas.fecha_actualizacion(self.tema, todos), "2026-12-24")
        tmp, h = _render(todos)
        self.addCleanup(tmp.cleanup)
        hoy = build.fmt_date_es(dt.date.today().isoformat())
        m = re.search(r'<div class="edition-date">([^<]*)</div>', h)
        self.assertEqual(m.group(1), hoy)
        self.assertIn("Actualización: 24-12-2026", h)
        ficha = re.search(r'<p class="tema-ficha-linea">(.*?)</p>', h).group(1)
        segmentos = re.findall(r'<span class="tema-ficha-seg">(.*?)</span>', ficha)
        limpio = [re.sub(r"<[^>]+>", "", x) for x in segmentos]
        self.assertEqual(limpio, ["RDL 46/2026", "Convalidado 22-12-2026", "BOE 16-12-2026", "Actualización: 24-12-2026"])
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
