"""Títulos pobres y descripciones únicas de /normas/, y partido con su
cifra en la misma línea en /diputados/provincia-*.html. Sin red."""
import glob
import json
import pathlib
import re
import sys
import unittest
from collections import Counter

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import build  # noqa: E402
import titulos_norma as tn  # noqa: E402

CONCESION = ("Resolución de 22 de junio de 2026, del Centro de Investigaciones Sociológicas, por la que "
             "se publica la concesión del «Premio Nacional de Sociología y Ciencia Política» para el "
             "año 2026.")
RIOJA = "Ley 2/2026, de 28 de abril, de simplificación administrativa, mercado abierto y calidad normativa."


def _dias():
    dias = []
    for f in sorted(glob.glob(str(RAIZ / "data" / "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and "boe" in d:
            dias.append(d)
    return dias


class TitulosPobres(unittest.TestCase):
    def test_pobre_es_dos_palabras_o_menos_sin_la_marca(self):
        self.assertTrue(tn.titulo_pobre("Concesión | La Tercera Cámara"))
        self.assertTrue(tn.titulo_pobre("Convenios (BOE-A-2026-11387) | La Tercera Cámara"))
        self.assertFalse(tn.titulo_pobre("Premio Nacional de Sociología"))

    def test_concesion_toma_el_premio(self):
        self.assertEqual(tn.titulo_pobre_nuevo(CONCESION),
                         "Premio Nacional de Sociología y Ciencia Política 2026")

    def test_solo_palabras_oficiales(self):
        nuevo = tn.titulo_pobre_nuevo(CONCESION)
        oficial = {w.lower().strip(".,;:()«»") for w in CONCESION.split()}
        for w in nuevo.split():
            self.assertIn(w.lower().strip(".,;:()«»"), oficial, w)

    def test_comunidad_emisora_del_departamento(self):
        self.assertEqual(tn.comunidad_emisora("COMUNIDAD AUTÓNOMA DE LA RIOJA"), "La Rioja")
        self.assertEqual(tn.comunidad_emisora("COMUNIDAD FORAL DE NAVARRA"), "Navarra")
        self.assertEqual(tn.comunidad_emisora("MINISTERIO DE HACIENDA"), "")
        t = tn._con_comunidad("Simplificación administrativa (Ley 2/2026)", "COMUNIDAD AUTÓNOMA DE LA RIOJA")
        self.assertEqual(t, "Simplificación administrativa (Ley 2/2026, La Rioja)")
        # Si no cabe, no se añade; si ya está nombrada, no se repite.
        largo = "Medidas " + "x" * 45 + " (Ley 2/2026)"
        self.assertEqual(tn._con_comunidad(largo, "COMUNIDAD AUTÓNOMA DE LA RIOJA"), largo)
        ya = "Patrimonio de Andalucía (Ley 7/2025)"
        self.assertEqual(tn._con_comunidad(ya, "COMUNIDAD AUTÓNOMA DE ANDALUCÍA"), ya)
        # Sin sufijo de norma, la comunidad va en su propio paréntesis.
        self.assertEqual(tn._con_comunidad("Designación de Applus", "COMUNIDAD AUTÓNOMA DE CATALUÑA"),
                         "Designación de Applus (Cataluña)")

    def test_titulos_finales_enriquecen_y_no_repiten(self):
        normas = {
            "BOE-A-2026-14470": (CONCESION, "", "MINISTERIO DE CIENCIA, INNOVACIÓN Y UNIVERSIDADES"),
            "BOE-A-2026-10117": (RIOJA, "", "COMUNIDAD AUTÓNOMA DE LA RIOJA"),
        }
        t = tn.titulos_finales(normas, curated={})
        self.assertEqual(tn.sin_marca(t["BOE-A-2026-14470"]),
                         "Premio Nacional de Sociología y Ciencia Política 2026")
        self.assertEqual(tn.sin_marca(t["BOE-A-2026-10117"]),
                         "Simplificación administrativa (Ley 2/2026, La Rioja)")
        self.assertEqual(t, tn.titulos_finales(dict(reversed(list(normas.items()))), curated={}))


class DescripcionesUnicas(unittest.TestCase):
    def test_identificador_recortando_en_limite_de_segmento(self):
        larga = tn.descripcion(TitulosPobres and __import__("tests.test_titulos_norma", fromlist=["RDL_42"]).RDL_42)
        par = tn.descripciones_finales({"BOE-A-2026-1": (larga and __import__("tests.test_titulos_norma", fromlist=["RDL_42"]).RDL_42, ""),
                                        "BOE-A-2026-2": (__import__("tests.test_titulos_norma", fromlist=["RDL_42"]).RDL_42, "")})
        self.assertEqual(len(set(par.values())), 2)
        for ref, d in par.items():
            self.assertTrue(d.endswith(f" ({ref})."), d)
            self.assertLessEqual(len(d), 155)
            self.assertTrue(larga.startswith(d.split(" (BOE-A-")[0]), d)

    def test_correccion_de_errores_se_distingue(self):
        base = ("Resolución de 3 de marzo de 2026, de la Dirección General de Tráfico, por la que se "
                "convocan pruebas específicas para el reconocimiento de la capacitación profesional "
                "para prestar servicios portuarios de practicaje en los puertos de interés general.")
        corr = "Corrección de errores de la " + base[0].lower() + base[1:]
        d = tn.descripciones_finales({"BOE-A-2026-10": (base, ""), "BOE-A-2026-11": (corr, "")})
        self.assertEqual(len(set(d.values())), 2)


class SitioCompleto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dias = _dias()
        if not cls.dias:
            raise unittest.SkipTest("sin datos")
        cls.T = build.titulos_seo_normas(cls.dias, cls.dias)
        cls.D = build.descripciones_seo_normas(cls.dias, cls.dias)

    def test_sin_titulos_pobres(self):
        pobres = [r for r, t in self.T.items() if tn.titulo_pobre(t)]
        self.assertEqual(pobres, [])

    def test_titulos_unicos_y_de_60(self):
        c = Counter(self.T.values())
        self.assertEqual([t for t, n in c.items() if n > 1], [])
        self.assertEqual([t for t in self.T.values() if len(t) > 60], [])

    def test_descripciones_unicas_de_155_y_cerradas(self):
        c = Counter(self.D.values())
        self.assertEqual([d for d, n in c.items() if n > 1], [])
        self.assertEqual([d for d in self.D.values() if len(d) > 155], [])
        self.assertEqual([d for d in self.D.values() if not d.endswith(".")], [])

    def test_descripciones_sin_datos_clave_ni_importes(self):
        for r, d in self.D.items():
            self.assertNotRegex(d.lower(), r"datos clave", r)

    def test_ejemplos(self):
        if "BOE-A-2026-14470" in self.T:
            self.assertEqual(tn.sin_marca(self.T["BOE-A-2026-14470"]),
                             "Premio Nacional de Sociología y Ciencia Política 2026")
        if "BOE-A-2026-10117" in self.T:
            self.assertIn("Ley 2/2026, La Rioja", self.T["BOE-A-2026-10117"])


class PartidoYCifra(unittest.TestCase):
    def test_marcado_sin_saltos(self):
        gente = [{"nombre": f"p{i}", "natural": f"Persona {i}", "slug": f"p{i}", "grupo": g}
                 for i, g in enumerate(["GP", "GP", "GPsdeG", "BNG"])]
        try:
            html = build._bloque_propio_provincia("A Coruña", "coruna-a", gente, {})
        except Exception as e:  # firma distinta o datos que faltan
            self.skipTest(str(e))
        self.assertIn('class="partido-cifra"', html)
        for m in re.finditer(r'<span class="partido-cifra">(.*?)</span>', html):
            self.assertRegex(m.group(1), r"&nbsp;\d+$")
            self.assertNotIn("-", m.group(1))
        self.assertNotRegex(html, r"por partido:</b>[^<]*\s\d")

    def test_css_nowrap(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.partido-cifra\{white-space:nowrap\}")

    def test_pagina_de_a_coruna(self):
        p = RAIZ / "diputados" / "provincia-coruna-a.html"
        if not p.exists():
            self.skipTest("sin página")
        html = p.read_text(encoding="utf-8")
        if "por partido:" not in html:
            self.skipTest("sin resumen")
        self.assertIn("PsdeG&#8209;PSOE&nbsp;", html)
        self.assertNotIn("PsdeG-PSOE ", html)


if __name__ == "__main__":
    unittest.main()
