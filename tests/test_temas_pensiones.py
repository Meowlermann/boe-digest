"""Tests deterministas para la plantilla temas.py y /pensiones/."""

from __future__ import annotations

import json
import pathlib
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

import build
import sitemap
import temas

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PENSIONES_JSON = RAIZ / "curated" / "temas" / "pensiones.json"
SITE = "https://terceracamara.es/"


def _story_26373(convalidado: bool = True, derogado: bool = False) -> dict:
    post = []
    if convalidado:
        post.append({
            "referencia": "BOE-A-2026-27038",
            "palabra": "SE PUBLICA Acuerdo de convalidación",
            "texto": ", por Resolución de 22 de diciembre de 2026",
        })
    elif derogado:
        post.append({
            "referencia": "BOE-A-2026-99999",
            "palabra": "SE PUBLICA Acuerdo de derogación",
            "texto": ", por Resolución de 22 de diciembre de 2026",
        })
    return {
        "ref": "BOE-A-2026-26373",
        "cat": "laboral",
        "headline": "PARA LA REVALORIZACIÓN DE LAS PENSIONES PÚBLICAS",
        "titulo_oficial": (
            "Real Decreto-ley 46/2026, de 15 de diciembre, para la revalorización "
            "de las pensiones públicas y otras medidas urgentes en materia de Seguridad Social."
        ),
        "referencias": {"anteriores": [], "posteriores": post},
    }


def _dia(fecha: str, stories: list[dict]) -> dict:
    return {"id": fecha, "boe": {"stories": stories}}


class TestCuratedPensiones(unittest.TestCase):
    def setUp(self):
        self.tema = json.loads(PENSIONES_JSON.read_text(encoding="utf-8"))

    def test_longitudes_seo(self):
        self.assertLessEqual(len(self.tema["title"]), 60, self.tema["title"])
        self.assertLessEqual(len(self.tema["description"]), 155, self.tema["description"])
        self.assertEqual(self.tema["ruta"], "pensiones/")

    def test_sin_palabra_prohibida_boletin(self):
        bruto = PENSIONES_JSON.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"bolet[ií]n", bruto, re.I))

    def test_todas_las_cifras_literales_en_texto_oficial(self):
        fuentes: dict[str, str] = {}
        fp = self.tema["fuente_principal"]
        fuentes[fp["ref"]] = (RAIZ / fp["texto_oficial"]).read_text(encoding="utf-8")
        for fa in self.tema.get("fuentes_adicionales") or []:
            fuentes[fa["ref"]] = (RAIZ / fa["texto_oficial"]).read_text(encoding="utf-8")

        comprobadas = 0
        for fila in self.tema["respuesta_directa"]["tabla"]["filas"]:
            ref = fila["fuente_ref"]
            self.assertIn(ref, fuentes)
            self.assertTrue(fila.get("articulo"))
            self.assertTrue(fila.get("url_boe", "").startswith("https://www.boe.es/"))
            for val in fila["valores_literales"]:
                self.assertIn(val, fuentes[ref], f"Falta {val!r} en {ref}")
                comprobadas += 1

        for sec in self.tema["secciones"]:
            for p in sec.get("puntos") or []:
                ref = p["fuente_ref"]
                self.assertTrue(p.get("articulo"))
                self.assertTrue(p.get("url_boe", "").startswith("https://www.boe.es/"))
                for val in p["valores_literales"]:
                    self.assertIn(val, fuentes[ref], f"Falta {val!r} en {ref}")
                    comprobadas += 1
            for tb in sec.get("tablas") or []:
                ref = tb["fuente_ref"]
                self.assertLessEqual(len(tb["columnas"]), 4)
                self.assertTrue(tb.get("articulo"))
                self.assertTrue(tb.get("url_boe", "").startswith("https://www.boe.es/"))
                for fila in tb["filas"]:
                    for val in fila["valores_literales"]:
                        self.assertIn(val, fuentes[ref], f"Falta {val!r} en {ref}")
                        comprobadas += 1

        for q in self.tema["faqs"]:
            ref = q["fuente_ref"]
            for val in q.get("valores_literales") or []:
                self.assertIn(val, fuentes[ref], f"Falta {val!r} en {ref}")
                comprobadas += 1

        self.assertGreaterEqual(comprobadas, 40)


class TestReglasYEstado(unittest.TestCase):
    def setUp(self):
        self.tema = json.loads(PENSIONES_JSON.read_text(encoding="utf-8"))

    def test_estado_convalidado_pendiente_derogado(self):
        est_conv = temas.estado_norma(self.tema, [_dia("2026-12-16", [_story_26373(convalidado=True)])])
        self.assertEqual(est_conv["estado"], "convalidado")
        self.assertEqual(est_conv["fecha"], "22 de diciembre de 2026")
        self.assertEqual(est_conv["ref_acuerdo"], "BOE-A-2026-27038")

        est_pend = temas.estado_norma(self.tema, [_dia("2026-12-16", [_story_26373(convalidado=False)])])
        self.assertEqual(est_pend["estado"], "pendiente")

        est_der = temas.estado_norma(self.tema, [_dia("2026-12-16", [_story_26373(convalidado=False, derogado=True)])])
        self.assertEqual(est_der["estado"], "derogado")

    def test_reglas_relacion_y_autoactualizacion(self):
        positivas = [
            _story_26373(),
            {"ref": "BOE-A-2026-2548", "titulo_oficial": "Real Decreto-ley 3/2026, para la revalorización de las pensiones públicas."},
            {"ref": "BOE-A-2026-11474", "titulo_oficial": "Real Decreto 416/2026, por el que se regula el régimen jurídico de la jubilación flexible."},
            {"ref": "BOE-A-2027-100", "titulo_oficial": "Real Decreto 1/2027, sobre revalorización de las pensiones del sistema de la Seguridad Social."},
        ]
        negativas = [
            {"ref": "BOE-A-2026-19423", "titulo_oficial": "Orden ECM/973/2026, tipología de los fondos de pensiones."},
            {"ref": "BOE-A-2026-14761", "titulo_oficial": "Orden PJC/683/2026, indemnizaciones por residencia en Illes Balears en aplicación del RDL 19/2026 de jubilación parcial."},
            {"ref": "BOE-A-2026-16623", "titulo_oficial": "Resolución por la que se publica Adenda al Convenio con Caixa d'Estalvis i Pensions."},
            {"ref": "BOE-A-2026-24185", "titulo_oficial": "Resolución del Banco de España de suspensión de la actividad."},
        ]
        for s in positivas:
            self.assertTrue(temas.norma_encaja(s, self.tema), s["ref"])
        for s in negativas:
            self.assertFalse(temas.norma_encaja(s, self.tema), s["ref"])

        rels = temas.normas_relacionadas(self.tema, [
            _dia("2026-12-16", [_story_26373()]),
            _dia("2027-01-20", [positivas[-1]]),
        ])
        self.assertEqual([r["ref"] for r in rels], ["BOE-A-2027-100", "BOE-A-2026-26373"])

    def test_enlaces_portada_y_normas(self):
        self.assertIn('href="/pensiones/"', temas.linea_portada())
        self.assertIn('href="/pensiones/"', temas.bloque_norma(_story_26373()))
        self.assertEqual(temas.bloque_norma({"ref": "BOE-A-2026-999", "titulo_oficial": "Orden sobre pesca marítima."}), "")


class TestRenderSitemapIndexNow(unittest.TestCase):
    def test_render_y_faq_jsonld(self):
        plantilla = (RAIZ / "template_norma.html").read_text(encoding="utf-8")
        todos = [_dia("2026-12-16", [_story_26373(convalidado=True)])]
        with tempfile.TemporaryDirectory() as tmp:
            raiz = pathlib.Path(tmp)
            salidas = temas.generar_paginas({
                "esc_html": build.esc_html, "esc_attr": build.esc_attr,
                "fmt_date_es": build.fmt_date_es, "jsonld_script": build.jsonld_script,
                "pagina_suelta": build._pagina_suelta, "plantilla": plantilla,
                "site_url": SITE, "raiz": raiz,
            }, todos)
            self.assertEqual(len(salidas), 1)
            self.assertEqual(salidas[0]["url"], SITE + "pensiones/")
            html_out = (raiz / "pensiones" / "index.html").read_text(encoding="utf-8")
            self.assertIn("<title>Subida de las pensiones en 2027: cuánto y desde cuándo (BOE)</title>", html_out)
            self.assertIn('rel="canonical" href="https://terceracamara.es/pensiones/"', html_out)
            self.assertIn("3,5 por ciento", html_out)
            self.assertIn("Convalidado por el Congreso", html_out)
            self.assertIn("22 de diciembre de 2026", html_out)
            self.assertIn("BOE-A-2026-27038", html_out)
            # Sin «boletín» fuera del pie oficial de la Agencia Estatal
            cuerpo = html_out.split('<article class="norma">', 1)[1].split("</article>", 1)[0]
            self.assertIsNone(re.search(r"bolet[ií]n", cuerpo, re.I))

            # Validar JSON-LD FAQPage y BreadcrumbList
            bloques = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html_out, re.S)
            tipos = []
            faq_node = None
            for bl in bloques:
                data = json.loads(bl)
                nodos = data if isinstance(data, list) else (data.get("@graph") or [data])
                for n in nodos:
                    t = n.get("@type")
                    tipos.append(t)
                    if t == "FAQPage":
                        faq_node = n
            self.assertIn("FAQPage", tipos)
            self.assertIn("BreadcrumbList", tipos)
            self.assertIsNotNone(faq_node)
            self.assertGreaterEqual(len(faq_node["mainEntity"]), 5)
            for q in faq_node["mainEntity"]:
                self.assertEqual(q["@type"], "Question")
                self.assertEqual(q["acceptedAnswer"]["@type"], "Answer")
                self.assertTrue(q["acceptedAnswer"]["text"])

    def test_sitemap_prioritario_e_indexnow(self):
        self.assertTrue(sitemap.RE_PRIORITARIA.match("pensiones/"))
        ficheros = sitemap.generar([{"url": SITE + "pensiones/", "lastmod": "2026-12-16"}], SITE)
        self.assertIn("sitemap-prioritario.xml", ficheros)
        pr = ET.fromstring(ficheros["sitemap-prioritario.xml"])
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [u.findtext("s:loc", namespaces=ns) for u in pr.findall("s:url", ns)]
        self.assertIn(SITE + "pensiones/", locs)

        urls_idx = build.lista_indexnow_repintado([])
        self.assertIn(SITE + "pensiones/", urls_idx)

    def test_plantilla_reutilizable_otro_tema(self):
        plantilla = (RAIZ / "template_norma.html").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            cur = pathlib.Path(tmp) / "cur"
            cur.mkdir()
            (cur / "smi.json").write_text(json.dumps({
                "slug": "smi", "ruta": "salario-minimo/", "miga": "Salario mínimo",
                "title": "Salario mínimo 2027 según el BOE",
                "description": "Cuantía oficial del SMI en 2027 según el BOE.",
                "headline": "Salario mínimo 2027",
                "standfirst": "Cuantía oficial.",
                "fuente_principal": {"ref": "BOE-A-2027-1", "nombre_corto": "RD 1/2027", "fecha_boe": "2027-01-15", "es_rdl": False},
                "reglas_relacion": {"refs_siempre": ["BOE-A-2027-1"]},
                "respuesta_directa": {"resumen": "Dato literal."},
                "secciones": [], "faqs": [],
            }), encoding="utf-8")
            out = pathlib.Path(tmp) / "site"
            salidas = temas.generar_paginas({
                "esc_html": build.esc_html, "esc_attr": build.esc_attr,
                "fmt_date_es": build.fmt_date_es, "jsonld_script": build.jsonld_script,
                "pagina_suelta": build._pagina_suelta, "plantilla": plantilla,
                "site_url": SITE, "raiz": out,
            }, [], carpeta_curated=cur)
            self.assertEqual(salidas[0]["url"], SITE + "salario-minimo/")
            self.assertTrue((out / "salario-minimo" / "index.html").exists())


if __name__ == "__main__":
    unittest.main()
