"""Pruebas de decretos-ley desde el BOE: convalidaciones y nuevos RDL.

Comprueba que:
1. Un RDL con resolución de convalidación publicada en el BOE (casos reales
   43/2026 y 44/2026) nunca aparece como «Aún sin votación publicada», tanto si
   la resolución llega por referencias posteriores del BOE como por pieza o
   referencias adicionales del día.
2. Un RDL nuevo que no está todavía en curated/decretos_ley.json (caso real
   46/2026, y 47/2026) se incorpora automáticamente desde data/*.json con su
   estado de convalidación si consta en el BOE.
3. Una derogación parcial de un RDL por otro real decreto-ley (caso real
   7/2026) no se confunde con una derogación parlamentaria por resolución.
4. La copia fija curated/decretos_ley.json y tools/generar_decretos_ley.py
   cumplen robots_boe.py y las correspondencias oficiales.
"""
from __future__ import annotations

import pathlib
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import decretos_ley as dl  # noqa: E402


RDL_43_SIN = {
    "boe": "BOE núm. 293, de 25/11/2026",
    "boe_fuente": "edición del BOE",
    "estado": "",
    "estado_campo": "",
    "expediente": "",
    "id_boe": "BOE-A-2026-24701",
    "numero": "Real Decreto-ley 43/2026",
    "organo": "",
    "resolucion": {},
    "titulo": ("Real Decreto-ley 43/2026, de 24 de noviembre, por el que se prorroga para 2027 "
               "la aplicación del Impuesto sobre el margen de intereses y comisiones de determinadas "
               "entidades financieras, se adoptan medidas de naturaleza tributaria para incentivar la "
               "actividad económica llevada a cabo por los trabajadores autónomos y medidas urgentes "
               "para el impulso de la competitividad económica."),
}

RDL_44_SIN = {
    "boe": "BOE núm. 293, de 25/11/2026",
    "boe_fuente": "edición del BOE",
    "estado": "",
    "estado_campo": "",
    "expediente": "",
    "id_boe": "BOE-A-2026-24702",
    "numero": "Real Decreto-ley 44/2026",
    "organo": "",
    "resolucion": {},
    "titulo": ("Real Decreto-ley 44/2026, de 24 de noviembre, de contratos de créditos al consumo "
               "y de protección de los prestatarios en la cesión de carteras de créditos dudosos."),
}


class TestConvalidacionesDesdeBoe(unittest.TestCase):
    def test_43_y_44_con_referencias_posteriores_no_salen_sin_votacion(self):
        datos = {"criterio": dl.ENTRADILLA, "decretos": [dict(RDL_43_SIN), dict(RDL_44_SIN)]}
        dias = [{
            "boe": {
                "numero": "293",
                "fechaISO": "2026-11-25",
                "stories": [
                    {
                        "ref": "BOE-A-2026-24701",
                        "titulo_oficial": RDL_43_SIN["titulo"],
                        "referencias": {
                            "anteriores": [],
                            "posteriores": [{
                                "referencia": "BOE-A-2026-27040",
                                "palabra": "SE PUBLICA Acuerdo de convalidación",
                                "texto": ", por Resolución de 22 de diciembre de 2026",
                            }],
                        },
                    },
                    {
                        "ref": "BOE-A-2026-24702",
                        "titulo_oficial": RDL_44_SIN["titulo"],
                        "referencias": {
                            "anteriores": [],
                            "posteriores": [{
                                "referencia": "BOE-A-2026-27041",
                                "palabra": "SE PUBLICA Acuerdo de convalidación",
                                "texto": ", por Resolución de 22 de diciembre de 2026",
                            }],
                        },
                    },
                ],
            }
        }]
        out = dl.completar_con_ediciones(datos, dias)
        por_num = {r["numero"]: r for r in out["decretos"]}
        for num, ref_res in (
            ("Real Decreto-ley 43/2026", "BOE-A-2026-27040"),
            ("Real Decreto-ley 44/2026", "BOE-A-2026-27041"),
        ):
            r = por_num[num]
            texto, fuente = dl.etiqueta(r)
            self.assertNotEqual(texto, dl.SIN_VOTACION, f"{num} no puede quedar sin votación")
            self.assertEqual(fuente, "resolucion")
            self.assertIn("Convalidado", texto)
            self.assertEqual(r["resolucion"]["id"], ref_res)

        panel = dl.panel_html(out, {}, lambda u: "", lambda i: f"/normas/{i}.html")
        self.assertNotIn(dl.SIN_VOTACION, panel)
        self.assertIn("BOE-A-2026-27040", panel)
        self.assertIn("BOE-A-2026-27041", panel)

    def test_43_y_44_con_resolucion_en_titulo_o_adicionales(self):
        datos = {"criterio": dl.ENTRADILLA, "decretos": [dict(RDL_43_SIN), dict(RDL_44_SIN)]}
        dias = [{
            "boe": {
                "numero": "318",
                "fechaISO": "2026-12-24",
                "stories": [{
                    "ref": "BOE-A-2026-27040",
                    "titulo_oficial": (
                        "Resolución de 22 de diciembre de 2026, del Congreso de los Diputados, "
                        "por la que se ordena la publicación del Acuerdo de convalidación del "
                        "Real Decreto-ley 43/2026, de 24 de noviembre."
                    ),
                    "materia": (
                        "PARTE DISPOSITIVA:\nDe conformidad con lo dispuesto en el artículo 86.2 "
                        "de la Constitución, la Diputación Permanente del Congreso de los Diputados, "
                        "en su sesión del día de hoy, acordó convalidar el Real Decreto-ley 43/2026, "
                        "de 24 de noviembre."
                    ),
                }],
                "referencias_adicionales": [{
                    "ref": "BOE-A-2026-27041",
                    "titulo_oficial": (
                        "Resolución de 22 de diciembre de 2026, del Congreso de los Diputados, "
                        "por la que se ordena la publicación del Acuerdo de convalidación del "
                        "Real Decreto-ley 44/2026, de 24 de noviembre, de contratos de créditos al consumo."
                    ),
                }],
            }
        }]
        out = dl.completar_con_ediciones(datos, dias)
        por_num = {r["numero"]: r for r in out["decretos"]}
        self.assertEqual(
            dl.etiqueta(por_num["Real Decreto-ley 43/2026"]),
            ("Convalidado por la Diputación Permanente", "resolucion"),
        )
        self.assertEqual(
            dl.etiqueta(por_num["Real Decreto-ley 44/2026"]),
            ("Convalidado por el Congreso", "resolucion"),
        )
        self.assertEqual(por_num["Real Decreto-ley 44/2026"]["resolucion"]["boe"], "BOE núm. 318, de 24/12/2026")
        self.assertEqual(dl.sin_correspondencia(out), [])

    def test_nuevo_rdl_46_y_47_se_incorporan_automaticamente(self):
        datos = {"criterio": dl.ENTRADILLA, "decretos": [dict(RDL_43_SIN), dict(RDL_44_SIN)]}
        dias = [
            {
                "boe": {
                    "numero": "311",
                    "fechaISO": "2026-12-16",
                    "stories": [{
                        "ref": "BOE-A-2026-26373",
                        "titulo_oficial": (
                            "Real Decreto-ley 46/2026, de 15 de diciembre, para la revalorización "
                            "de las pensiones públicas y otras medidas urgentes en materia de Seguridad Social."
                        ),
                        "referencias": {
                            "anteriores": [],
                            "posteriores": [{
                                "referencia": "BOE-A-2026-27038",
                                "palabra": "SE PUBLICA Acuerdo de convalidación",
                                "texto": ", por Resolución de 22 de diciembre de 2026",
                            }],
                        },
                    }],
                }
            },
            {
                "boe": {
                    "numero": "316",
                    "fechaISO": "2026-12-22",
                    "stories": [{
                        "ref": "BOE-A-2026-26785",
                        "titulo_oficial": (
                            "Real Decreto-ley 47/2026, de 21 de diciembre, de medidas urgentes "
                            "en materia de seguridad vial."
                        ),
                        "referencias": {"anteriores": [], "posteriores": []},
                    }],
                }
            },
        ]
        out = dl.completar_con_ediciones(datos, dias)
        por_num = {r["numero"]: r for r in out["decretos"]}
        self.assertIn("Real Decreto-ley 46/2026", por_num)
        self.assertIn("Real Decreto-ley 47/2026", por_num)

        rdl46 = por_num["Real Decreto-ley 46/2026"]
        self.assertEqual(rdl46["id_boe"], "BOE-A-2026-26373")
        self.assertEqual(rdl46["boe"], "BOE núm. 311, de 16/12/2026")
        self.assertEqual(dl.etiqueta(rdl46), ("Convalidado por el Congreso", "resolucion"))
        self.assertEqual(rdl46["resolucion"]["id"], "BOE-A-2026-27038")

        rdl47 = por_num["Real Decreto-ley 47/2026"]
        self.assertEqual(dl.etiqueta(rdl47), (dl.SIN_VOTACION, ""))

        panel = dl.panel_html(out, {}, lambda u: "", lambda i: f"/normas/{i}.html")
        self.assertIn("Real Decreto-ley 46/2026", panel)
        self.assertIn("BOE-A-2026-27038", panel)
        self.assertIn("Real Decreto-ley 47/2026", panel)

    def test_derogacion_parcial_por_otro_rdl_no_es_derogacion_parlamentaria(self):
        refs = {
            "posteriores": [
                {
                    "referencia": "BOE-A-2026-14112",
                    "palabra": "SE DEROGA",
                    "texto": "el art.13.6, SE MODIFICA los arts. 11.7, por Real Decreto-ley 18/2026, de 29 de junio",
                },
                {
                    "referencia": "BOE-A-2026-7125",
                    "palabra": "SE PUBLICA Acuerdo de convalidación",
                    "texto": ", por Resolución de 26 de marzo de 2026",
                },
            ]
        }
        res = dl.resolucion_de_referencias("Real Decreto-ley 7/2026", refs)
        self.assertIsNotNone(res)
        self.assertEqual(res["id"], "BOE-A-2026-7125")
        self.assertEqual(res["acuerdo"], "Acuerdo de convalidación")

    def test_derogacion_parlamentaria_por_resolucion(self):
        refs = {
            "posteriores": [{
                "referencia": "BOE-A-2026-23754",
                "palabra": "SE DEROGA",
                "texto": "por Resolución de 12 de noviembre de 2026",
            }]
        }
        res = dl.resolucion_de_referencias("Real Decreto-ley 28/2026", refs)
        self.assertIsNotNone(res)
        self.assertEqual(res["id"], "BOE-A-2026-23754")
        self.assertEqual(res["acuerdo"], "Acuerdo de derogación")

    def test_copia_fija_actualizada_y_sin_xml_prohibido(self):
        d = dl.cargar()
        por_num = {r["numero"]: r for r in d["decretos"]}
        for n, ref_res in (
            (42, "BOE-A-2026-27039"),
            (43, "BOE-A-2026-27040"),
            (44, "BOE-A-2026-27041"),
            (45, "BOE-A-2026-27037"),
            (46, "BOE-A-2026-27038"),
        ):
            r = por_num[f"Real Decreto-ley {n}/2026"]
            texto, _ = dl.etiqueta(r)
            self.assertNotEqual(texto, dl.SIN_VOTACION, f"RDL {n}/2026")
            self.assertEqual(r["resolucion"]["id"], ref_res)
        for n in (47, 48, 49):
            self.assertIn(f"Real Decreto-ley {n}/2026", por_num)
        self.assertEqual(dl.sin_correspondencia(d), [])

        gen_src = (RAIZ / "tools" / "generar_decretos_ley.py").read_text(encoding="utf-8")
        self.assertNotIn("diario_boe/xml.php", gen_src)
        self.assertIn("robots_boe.permitido", gen_src)


if __name__ == "__main__":
    unittest.main()
