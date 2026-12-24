"""PR-E3: guía oficial de sueldos de funcionarios (/empleo/sueldos-funcionarios.html).

Coherencia aritmética de empleo_sueldos.py, render de la página, inclusión en
sitemap-empleo.xml, enlaces desde /empleo/ y desde las fichas con subgrupo
verificado (y ausencia cuando no lo hay), y que no se calculan fechas. Sin red."""
import pathlib
import re
import sys
import tempfile
import unittest
from decimal import Decimal

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

import empleo as em  # noqa: E402
import empleo_sueldos as es  # noqa: E402
import sitemap as sm  # noqa: E402
from test_empleo import h_prueba  # noqa: E402

NOINDEX = '<meta name="robots" content="noindex, follow">'
SITIO = "https://terceracamara.es/"

# Cifras oficiales de la tabla «Retribuciones del personal funcionario 2026»
# (D.G. de Costes de Personal), copiadas a mano de la fuente.
OFICIAL = {
    "A1": ("18358.98", "856.05", "706.60", 24, 30, "10207.96", "16964.78"),
    "A2": ("16143.90", "874.83", "585.96", 20, 26, "7700.14", "12227.32"),
    "B": ("14395.12", "906.26", "524.46", 18, 24, "6914.04", "10207.96"),
    "C1": ("12364.40", "778.42", "452.42", 16, 22, "6128.22", "8928.22"),
    "C2": ("10480.46", "742.75", "313.68", 14, 18, "5341.98", "6914.04"),
    "AP": ("9604.98", "686.07", "236.60", 7, 14, "3178.98", "5341.98"),
}


class TestDatos(unittest.TestCase):
    def test_aritmetica(self):
        self.assertEqual(es.comprobar_aritmetica(), [])

    def test_cifras_iguales_a_la_tabla_oficial(self):
        for c, (anual, extra, tri, nmin, nmax, dmin, dmax) in OFICIAL.items():
            with self.subTest(c):
                r = es.resumen_grupo(c)
                self.assertEqual(r["anual"], Decimal(anual))
                self.assertEqual(r["extra"], Decimal(extra))
                self.assertEqual(r["trienio_anual"], Decimal(tri))
                self.assertEqual((r["nivel_min"], r["nivel_max"]), (nmin, nmax))
                self.assertEqual(r["destino_min"], Decimal(dmin))
                self.assertEqual(r["destino_max"], Decimal(dmax))
                self.assertEqual(r["total_min"], Decimal(anual) + Decimal(dmin))
                self.assertEqual(r["total_max"], Decimal(anual) + Decimal(dmax))

    def test_destino_anual_14_percepciones(self):
        # Nivel 30: 1.211,77 €/mes × 14 = 16.964,78 €; nivel 24: 729,14 × 14.
        self.assertEqual(Decimal(es.DESTINO_ANUAL[30]), Decimal("1211.77") * 14)
        self.assertEqual(Decimal(es.DESTINO_ANUAL[24]), Decimal("729.14") * 14)
        self.assertEqual(len(es.DESTINO_ANUAL), 30)

    def test_formato_euros(self):
        self.assertEqual(es.euros("18358.98"), "18.358,98 €")
        self.assertEqual(es.euros(Decimal("706.6")), "706,60 €")

    def test_anclas_y_urls(self):
        self.assertEqual(es.ancla_grupo("A1"), "grupo-a1")
        self.assertEqual(es.ancla_grupo("b"), "grupo-b")
        self.assertEqual(es.ancla_grupo("AP"), "agrupaciones-profesionales")
        self.assertEqual(es.url_sueldos_grupo("C2"), "/empleo/sueldos-funcionarios.html#grupo-c2")
        self.assertEqual(es.url_sueldos_grupo(), "/empleo/sueldos-funcionarios.html")
        self.assertIsNone(es.resumen_grupo("X9"))

    def test_grupos_de_ficha(self):
        self.assertEqual(es.grupos_de_ficha("A2"), ["A2"])
        self.assertEqual(es.grupos_de_ficha("A1, A2"), ["A1", "A2"])
        self.assertEqual(es.grupos_de_ficha(None), [])
        self.assertEqual(es.grupos_de_ficha(""), [])
        self.assertEqual(es.grupos_de_ficha("Varios grupos"), [])
        self.assertEqual(es.grupos_de_ficha("A1, laboral"), [])

    def test_fuentes_oficiales(self):
        f = es.FUENTE
        for k in ("tabla_url", "cuantias_url", "pagina_hacienda"):
            self.assertIn("sepg.pap.hacienda.gob.es", f[k])
        for k in ("norma_url", "norma_2027_url", "niveles_url", "niveles_ap_url", "ebep_url"):
            self.assertIn("boe.es", f[k])
        self.assertEqual(f["anio"], 2026)


def _estado():
    base = {"fecha": "2026-12-22", "tipo": "convocatoria", "dept": "MINISTERIO DEL INTERIOR",
            "prov": ["madrid"], "proc": "Oposición", "leido": em.LECTURA_ESTADO}
    regs = {
        "BOE-A-2026-26508": {**base, "id": "BOE-A-2026-26508",
                             "titulo": "Resolución por la que se convoca proceso selectivo en el Cuerpo Especial.",
                             "campos": {"cuerpo": "Cuerpo Especial", "grupo": "A2", "plazas": 126}},
        "BOE-A-2026-26509": {**base, "id": "BOE-A-2026-26509",
                             "titulo": "Resolución por la que se convoca proceso selectivo en el Cuerpo Técnico.",
                             "campos": {"cuerpo": "Cuerpo Técnico", "grupo": "B"}},
        "BOE-A-2026-26510": {**base, "id": "BOE-A-2026-26510",
                             "titulo": "Resolución por la que se convoca proceso selectivo en varios cuerpos.",
                             "campos": {"cuerpo": "Varios cuerpos", "grupo": "C1, C2"}},
        "BOE-A-2026-26852": {**base, "id": "BOE-A-2026-26852", "dept": "UNIVERSIDADES",
                             "titulo": "Resolución por la que se convoca concurso de acceso a plazas de cuerpos docentes.",
                             "campos": {"cuerpo": "Cuerpos docentes universitarios"}},
    }
    return {"version": 1, "dias": {"2026-12-22": {"incluidos": 4}}, "registros": regs}


class TestPaginas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.carpeta = pathlib.Path(self.tmp.name) / "empleo"
        h, self.escritos = h_prueba(self.carpeta)
        h["hoy"] = "2026-12-22"
        h["plantilla"] = NOINDEX
        base = h["pagina_suelta"]

        def con_pl(pl, carpeta, nombre, frag):
            base(pl, carpeta, nombre, frag)
            ruta = carpeta / nombre
            ruta.write_text(pl + "\n" + ruta.read_text(encoding="utf-8"), encoding="utf-8")

        h["pagina_suelta"] = con_pl
        self.salidas = em.generar_paginas(h, _estado())

    def tearDown(self):
        self.tmp.cleanup()

    def _leer(self, nombre):
        return (self.carpeta / nombre).read_text(encoding="utf-8")

    def test_pagina_sueldos(self):
        html = self._leer("sueldos-funcionarios.html")
        self.assertIn('<meta name="robots" content="index, follow">', html)
        self.assertIn('<a href="../">Portada</a> › <a href="./">Empleo público</a> › '
                      '<span aria-current="page">Sueldos de funcionarios</span>', html)
        self.assertIn("HEADLINE=Sueldos de funcionarios por grupo (A1–C2)", html)
        for a in ("grupo-a1", "grupo-a2", "grupo-b", "grupo-c1", "grupo-c2", "agrupaciones-profesionales"):
            self.assertIn(f'id="{a}"', html)
        self.assertIn('"@type": "WebPage"', html)
        self.assertIn('"@type": "BreadcrumbList"', html)
        self.assertNotIn("JobPosting", html)
        self.assertIn("no se estiman aquí", html)
        self.assertIn("complemento específico", html)
        self.assertIn("sepg.pap.hacienda.gob.es", html)
        self.assertIn("BOE-A-2025-24445", html)
        self.assertIn("vigentes en 2026", html)
        self.assertNotIn("boletín", html.lower().replace("boletín oficial del estado", ""))
        # tablas de 4 columnas como máximo
        for tabla in re.findall(r"<table\b.*?</table>", html, re.S):
            cab = re.search(r"<thead>(.*?)</thead>", tabla, re.S).group(1)
            self.assertLessEqual(len(re.findall(r"<th\b", cab)), 4)
        self.assertEqual(len(re.findall(r"<table\b", html)), 2)
        for cifra in ("18.358,98", "10.480,46", "9.604,98", "35.323,76", "15.822,44", "12.783,96"):
            self.assertIn(cifra, html)
        salida = [s for s in self.salidas if s["url"] == SITIO + "empleo/sueldos-funcionarios.html"]
        self.assertEqual(len(salida), 1)
        self.assertTrue(salida[0]["indexable"])

    def test_no_calcula_fechas(self):
        html = self._leer("sueldos-funcionarios.html")
        self.assertNotRegex(html.lower(), r"cierra el|fin de plazo|hasta el \d|quedan \d|días restantes:")

    def test_enlace_desde_hub(self):
        hub = self._leer("index.html")
        self.assertIn('href="sueldos-funcionarios.html"', hub)

    def test_enlace_desde_fichas_con_grupo(self):
        f = self._leer("BOE-A-2026-26508.html")
        self.assertIn('<dt>Subgrupo</dt><dd>A2 <span class="em-ficha-sueldo">'
                      '(<a href="sueldos-funcionarios.html#grupo-a2">Sueldo oficial A2 →</a>)</span></dd>', f)
        b = self._leer("BOE-A-2026-26509.html")
        self.assertIn('<dt>Grupo</dt><dd>B <span class="em-ficha-sueldo">'
                      '(<a href="sueldos-funcionarios.html#grupo-b">Sueldo oficial B →</a>)</span></dd>', b)
        varios = self._leer("BOE-A-2026-26510.html")
        self.assertIn('href="sueldos-funcionarios.html#grupo-c1"', varios)
        self.assertIn('href="sueldos-funcionarios.html#grupo-c2"', varios)

    def test_sin_enlace_si_no_hay_grupo(self):
        f = self._leer("BOE-A-2026-26852.html")
        self.assertNotIn("sueldos-funcionarios", f)

    def test_sitemap_empleo(self):
        entradas = [{"url": s["url"], "lastmod": s["lastmod"]} for s in self.salidas if s["indexable"]]
        ficheros = sm.generar(entradas, SITIO)
        self.assertIn(SITIO + "empleo/sueldos-funcionarios.html", ficheros["sitemap-empleo.xml"])
        self.assertNotIn("sueldos-funcionarios", ficheros.get("sitemap-otros.xml", ""))
        self.assertEqual(sm.seccion(SITIO + "empleo/sueldos-funcionarios.html", "2026-01-01", SITIO), "empleo")


if __name__ == "__main__":
    unittest.main()
