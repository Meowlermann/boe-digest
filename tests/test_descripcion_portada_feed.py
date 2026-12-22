"""PR «Sitio: descripción de portada y del feed»: la descripción de portada
(meta, OG, Twitter, JSON-LD WebSite) y el <description> de cada item de
/feed.xml salen de build_meta_description(); nunca acaban cortadas con «…»."""
import unittest
from unittest import mock

import build

LARGO = ("por la que se publica el Convenio entre el Instituto Cervantes y la Federación de "
         "la Industria del Español como Recurso Económico para la promoción de la lengua "
         "española en el exterior y la mejora de la enseñanza")
TITULOS = [
    "Resolución de 1 de diciembre de 2026, de la Secretaría General Técnica, " + LARGO + ".",
    "Orden TMS/1/2026, de 5 de enero, por la que se modifica la Orden TMS/368/2019, de 28 de "
    "marzo, por la que se desarrolla el Real Decreto 1069/2017, de 22 de diciembre, por el que "
    "se aprueba el Reglamento de la Ley de Prevención del Fraude en el ámbito del empleo.",
    "Real Decreto-ley 1/2026, de 2 de enero, de medidas urgentes.",
    "Resolución de 3 de enero de 2026 " + "palabra " * 60,
    "Anuncio … con puntos suspensivos en el propio título oficial de la norma... que sigue",
]


def _dia(titulo, fecha="2026-12-08", archivo=False, cortes=0, n=16):
    story = {"titulo_oficial": titulo, "title": titulo}
    day = {"id": fecha, "boe": {"stories": [story] * n},
           "cortes": {"feed": [{"headline": "x"}] * cortes}}
    if archivo:
        day["archivo"] = True
    return day, story


class DescripcionCerrada(unittest.TestCase):
    def _comprobar(self, d):
        self.assertNotIn("…", d)
        self.assertFalse(d.endswith("..."), d)
        self.assertLessEqual(len(d), 155, d)
        self.assertTrue(d.endswith("."), d)
        ultima = d.rstrip(".").split()[-1].lower().strip(",;:")
        self.assertNotIn(ultima, build.CONECTORES_FINALES, d)

    def test_titulos_largos(self):
        for titulo in TITULOS:
            for archivo in (False, True):
                for cortes in (0, 3, 12):
                    day, story = _dia(titulo, archivo=archivo, cortes=cortes)
                    with mock.patch.object(build, "lead_story", return_value=story), \
                         mock.patch.object(build, "titulo_oficial_de", return_value=titulo):
                        d = build.build_meta_description(day)
                    with self.subTest(titulo=titulo[:40], archivo=archivo, cortes=cortes):
                        self._comprobar(d)

    def test_cifras_reales(self):
        day, story = _dia(TITULOS[0], cortes=3, n=16)
        with mock.patch.object(build, "lead_story", return_value=story), \
             mock.patch.object(build, "titulo_oficial_de", return_value=TITULOS[0]):
            d = build.build_meta_description(day)
        self.assertIn("16 disposiciones del BOE del 8 de diciembre y 3 piezas de las Cortes.", d)

    def test_sin_lead(self):
        day, _ = _dia("", n=0)
        with mock.patch.object(build, "lead_story", return_value=None):
            d = build.build_meta_description(day)
        self._comprobar(d)

    def test_titulo_corto_entero(self):
        t = TITULOS[2]
        day, story = _dia(t)
        with mock.patch.object(build, "lead_story", return_value=story), \
             mock.patch.object(build, "titulo_oficial_de", return_value=t):
            d = build.build_meta_description(day)
        gancho = build.primera_mayuscula(build.objeto_de(t).rstrip(" ."))
        self.assertTrue(d.startswith(gancho + "."), d)


if __name__ == "__main__":
    unittest.main()
