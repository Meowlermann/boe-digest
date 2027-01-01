import copy
import json
import sys
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402
import vigencia  # noqa: E402


def pieza(ref, datos, materia=""):
    return {
        "ref": ref, "cat": "otros", "size": "sm",
        "headline": "Titular de prueba", "titulo_oficial": "Norma de prueba",
        "datos": dict(datos), "materia": materia,
        "body": [build.frase_datos_clave(datos), "Lo que dice la norma: cita literal."],
    }


def dia(fecha, s):
    return {"id": fecha, "boe": {"fechaISO": fecha, "stories": [s]}}


def ficha(s, d):
    soup = BeautifulSoup("<dl>" + build._ficha_filas(s, d) + "</dl>", "html.parser")
    return {dt.get_text(): dt.find_next_sibling("dd").get_text() for dt in soup.find_all("dt")}


TEXTO_24701 = (
    "Con efectos desde el 1 de enero de 2027, se modifica el apartado 11 del artículo 101 "
    "de la Ley 35/2006.\n"
    "El plazo será desde el día siguiente a la fecha de publicación en el «Boletín Oficial "
    "del Estado» del presente real decreto-ley hasta el 31 de diciembre de 2026."
)
TEXTO_2144 = (
    "El programa de ayudas estará en vigor desde el día siguiente de la publicación de "
    "este real decreto en el “Boletín Oficial del Estado” hasta el 31 de diciembre de 2025."
)


class Vigencia(unittest.TestCase):
    def assert_oculta(self, s, d):
        copia = copy.deepcopy(s)
        f = ficha(s, d)
        self.assertEqual(f["Vigencia"], "consúltala en el texto del BOE")
        self.assertNotIn("Hasta", f)
        cuerpo = build.cuerpo_boe_ssr(s, d)
        self.assertNotIn("en vigor del", cuerpo)
        self.assertNotIn("con efecto hasta", cuerpo)
        self.assertIn("cita literal", cuerpo)
        self.assertEqual(s, copia)

    def test_24701_no_muestra_un_periodo_invertido(self):
        s = pieza("BOE-A-2026-24701",
                  {"desde": "1 de enero de 2027", "hasta": "31 de diciembre de 2026",
                   "importe": "85.000 euros", "vigor": "el día siguiente al de su publicación"})
        d = dia("2026-11-25", s)
        self.assert_oculta(s, d)
        self.assertEqual(ficha(s, d)["Importe"], "85.000 euros")
        self.assertIn("Entrada en vigor", ficha(s, d))
        self.assertIn("importe: 85.000 euros", build.cuerpo_boe_ssr(s, d))
        extraido = build.datos_clave(TEXTO_24701)
        self.assertNotIn("desde", extraido)
        self.assertNotIn("hasta", extraido)

    def test_2144_no_muestra_final_anterior_a_publicacion(self):
        s = pieza("BOE-A-2026-2144",
                  {"hasta": "31 de diciembre de 2025",
                   "vigor": "el día siguiente al de su publicación"}, TEXTO_2144)
        d = dia("2026-01-30", s)
        self.assert_oculta(s, d)
        self.assertIn("Entrada en vigor", ficha(s, d))
        self.assertTrue(build._corregir_vigencia_render(s, d))
        self.assertNotIn("hasta", s["datos"])
        self.assertEqual(s["body"], ["Lo que dice la norma: cita literal."])
        self.assertFalse(build._corregir_vigencia_render(s, d))

    def test_conserva_intervalo_literal_y_fecha_final(self):
        texto = "Esta prórroga surtirá efectos desde el 8 de octubre de 2026 hasta el 22 de octubre de 2026."
        self.assertEqual(
            {k: v for k, v in build.datos_clave(texto).items() if k in ("desde", "hasta")},
            {"desde": "8 de octubre de 2026", "hasta": "22 de octubre de 2026"},
        )
        s = pieza("BOE-A-2026-999991",
                  {"desde": "8 de octubre de 2026", "hasta": "22 de octubre de 2026"}, texto)
        self.assertEqual(ficha(s, dia("2026-10-07", s))["Vigencia"],
                         "del 8 de octubre de 2026 al 22 de octubre de 2026")
        s2 = pieza("BOE-A-2026-999992", {"hasta": "30 de enero de 2026"},
                   "El convenio tendrá vigencia hasta el 30 de enero de 2026.")
        self.assertEqual(ficha(s2, dia("2026-01-30", s2))["Hasta"], "30 de enero de 2026")

    def test_oculta_fechas_combinadas_aunque_esten_en_orden(self):
        texto = ("Con efectos desde el 1 de enero de 2026, se modifica la ley.\n"
                 "El tipo cero se aplicará hasta el 31 de diciembre de 2027.")
        d = {"desde": "1 de enero de 2026", "hasta": "31 de diciembre de 2027"}
        self.assertNotIn("hasta", build.datos_clave(texto))
        s = pieza("BOE-A-2026-999993", d, texto)
        self.assert_oculta(s, dia("2026-01-10", s))

    def test_corrige_con_una_prorroga_literal_unica(self):
        texto = "Las partes acuerdan prorrogar desde el 1 de enero de 2026 hasta 31 de diciembre de 2029."
        s = pieza("BOE-A-2026-400",
                  {"hasta": "31 de diciembre de 2025", "plazo": "diez días"}, texto)
        d = dia("2026-01-07", s)
        self.assertEqual(ficha(s, d)["Vigencia"],
                         "del 1 de enero de 2026 al 31 de diciembre de 2029")
        self.assertIn("Datos clave: en vigor del 1 de enero de 2026 al 31 de diciembre de 2029; "
                      "plazo de diez días.", build.cuerpo_boe_ssr(s, d))

    def test_varias_alternativas_ocultan_el_campo(self):
        texto = ("El convenio tendrá vigencia hasta el 31 de diciembre de 2028. "
                 "El otro convenio tendrá vigencia hasta el 31 de diciembre de 2029.")
        s = pieza("BOE-A-2026-999994", {"hasta": "31 de diciembre de 2025"}, texto)
        self.assert_oculta(s, dia("2026-01-30", s))
        unico = ("Los gastos serán hasta el 1 de marzo de 2027. "
                 "Las solicitudes se presentarán hasta el 2 de abril de 2027.")
        self.assertNotIn("hasta", build.datos_clave(unico))

    def test_fecha_invalida_y_retroactividad_literal(self):
        s = pieza("BOE-A-2026-999995", {"hasta": "31 de febrero de 2027"})
        self.assert_oculta(s, dia("2026-01-30", s))
        texto = "Surtirá efectos desde el 1 de enero de 2026 hasta el 31 de diciembre de 2026."
        s = pieza("BOE-A-2026-999996",
                  {"desde": "1 de enero de 2026", "hasta": "31 de diciembre de 2026"}, texto)
        self.assertIn("Vigencia", ficha(s, dia("2026-02-04", s)))

    def test_evidencia_historica_es_valida(self):
        datos = json.loads(vigencia.HISTORICO.read_text(encoding="utf-8"))
        self.assertTrue(datos)
        for ref, e in datos.items():
            self.assertIsNotNone(vigencia.fecha(e["hasta"]), ref)


if __name__ == "__main__":
    unittest.main()
