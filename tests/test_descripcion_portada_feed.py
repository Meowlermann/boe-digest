"""PR «Sitio: descripción de portada y del feed».

- Ediciones y items de /feed.xml (build_meta_description): el objeto de la
  disposición principal va ENTERO o no va; si no cabe, resumen determinista
  de la edición. Nunca un recorte parcial con punto ni con «…».
- Portada y JSON-LD WebSite (build_portada_description): qué es el sitio y
  las cifras de la edición, contadas en los datos."""
import json
import unittest
from pathlib import Path
from unittest import mock

import build

LARGO = ("por la que se publica el Convenio entre el Instituto Cervantes y la Federación de "
         "la Industria del Español como Recurso Económico para la promoción de la lengua "
         "española en el exterior y la mejora de la enseñanza")
CIFRA = ("Ley 9/2026, de 4 de diciembre, de concesión de un suplemento de crédito por importe "
         "de 346.333,00 euros y de un crédito extraordinario por importe de 5.271.250,00 euros "
         "en el presupuesto del Ministerio.")
TITULOS = [
    "Resolución de 1 de diciembre de 2026, de la Secretaría General Técnica, " + LARGO + ".",
    CIFRA,
    "Real Decreto-ley 1/2026, de 2 de enero, de medidas urgentes.",
    "Resolución de 3 de enero de 2026 " + "palabra " * 60,
    "Anuncio … con puntos suspensivos en el propio título oficial de la norma... que sigue",
]


def _dia(titulo, fecha="2026-12-08", archivo=False, cortes=0, n=16):
    story = {"titulo_oficial": titulo, "title": titulo, "cat": "fiscal"}
    otros = [{"cat": "otros"}] * (n - 1) if n else []
    day = {"id": fecha, "boe": {"stories": ([story] + otros) if n else []},
           "cortes": {"feed": [{"headline": "x"}] * cortes}}
    if archivo:
        day["archivo"] = True
    return day, story


def _sin_recorte(test, d, objeto=None):
    test.assertNotIn("…", d)
    test.assertFalse(d.endswith("..."), d)
    test.assertLessEqual(len(d), 155, d)
    test.assertTrue(d.endswith("."), d)
    if objeto:
        # O el objeto completo, o nada de él: nunca un trozo.
        gancho = build.primera_mayuscula(" ".join(objeto.split()).rstrip(" .,;:"))
        primeras = " ".join(gancho.split()[:4])
        if primeras in d:
            test.assertIn(gancho, d)


class DescripcionSinRecortes(unittest.TestCase):
    def test_titulos_largos_y_cifras(self):
        for titulo in TITULOS:
            for archivo in (False, True):
                for cortes in (0, 3, 12):
                    day, story = _dia(titulo, archivo=archivo, cortes=cortes)
                    with mock.patch.object(build, "lead_story", return_value=story):
                        d = build.build_meta_description(day)
                    with self.subTest(titulo=titulo[:40], archivo=archivo, cortes=cortes):
                        _sin_recorte(self, d, build.objeto_de(titulo))
                        self.assertNotIn("346.333.", d)

    def test_resumen_con_cifras_reales(self):
        day, story = _dia(TITULOS[0], cortes=3, n=16)
        with mock.patch.object(build, "lead_story", return_value=story):
            d = build.build_meta_description(day)
        self.assertTrue(d.startswith("El BOE del 8 de diciembre: 16 disposiciones (1 fiscal)"), d)
        self.assertIn("3 piezas de las Cortes", d)

    def test_titulo_corto_entero(self):
        t = TITULOS[2]
        day, story = _dia(t)
        with mock.patch.object(build, "lead_story", return_value=story):
            d = build.build_meta_description(day)
        self.assertEqual(d, "Medidas urgentes. 16 disposiciones del BOE del 8 de diciembre.")

    def test_sin_lead(self):
        day, _ = _dia("", n=0)
        with mock.patch.object(build, "lead_story", return_value=None):
            _sin_recorte(self, build.build_meta_description(day))


class Portada(unittest.TestCase):
    def test_identidad_y_edicion(self):
        day, _ = _dia(TITULOS[0], fecha="2026-12-22", cortes=2)
        d = build.build_portada_description(day)
        self.assertEqual(d, "BOE, oposiciones, empleo público y Cortes en lenguaje claro, con "
                            "la fuente oficial. 22 de diciembre: 16 normas del BOE y 2 piezas de "
                            "las Cortes.")
        self.assertLessEqual(len(d), 155)
        _sin_recorte(self, d)

    def test_website_usa_la_descripcion_del_sitio(self):
        day, story = _dia(TITULOS[0], fecha="2026-12-22")
        with mock.patch.object(build, "lead_story", return_value=story):
            for ld in (build.jsonld_portada(day, build.SITE_URL),
                       build.jsonld_for_day(day, build.SITE_URL + "ediciones/2026-12-22.html")):
                self.assertIn(build.SITE_DESC, ld)


DATA = Path(build.DATA_DIR)


@unittest.skipUnless(DATA.is_dir() and any(DATA.glob("20*.json")), "sin data/ real")
class EdicionesReales(unittest.TestCase):
    def test_todas_las_ediciones(self):
        fichas = sorted(DATA.glob("20*.json"))
        vistas = set()
        for f in fichas:
            day = json.loads(f.read_text())
            if "id" not in day:
                continue
            d = build.build_meta_description(day)
            lead = build.lead_story(day)
            with self.subTest(dia=day["id"]):
                _sin_recorte(self, d, build.objeto_de(build.titulo_oficial_de(lead)) if lead else None)
                _sin_recorte(self, build.build_portada_description(day))
            vistas.add(d)
        # Los últimos 20 días (los del feed) no repiten texto.
        ult = [build.build_meta_description(json.loads(f.read_text())) for f in fichas[-20:]]
        self.assertEqual(len(ult), len(set(ult)))


if __name__ == "__main__":
    unittest.main()
