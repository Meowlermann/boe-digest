import unittest

import titulares_rotos as tr


OFICIAL_27598 = (
    "Orden PJC/1413/2026, de 29 de diciembre, por la que se determina la "
    "aplicación del Real Decreto 1617/2007, de 7 de diciembre, por el que se "
    "establecen medidas para la mejora de la protección de los puertos y del "
    "transporte marítimo, al puerto de Ceuta respecto de las instalaciones que "
    "presten servicio a buques de pasaje de clase B dedicados al tráfico nacional."
)
OFICIAL_27601 = "Ley Foral 18/2026, de 23 de noviembre, de Industria y de Fomento Empresarial."


class TitularesRotos(unittest.TestCase):
    def test_dos_casos_del_31_de_diciembre(self):
        roto = "DETERMINA LA APLICACIÓN POR EL QUE SE ESTABLECEN MEDIDAS"
        self.assertTrue(tr.motivo_fragmento(roto))
        nuevo = tr.titular_visible(roto, OFICIAL_27598)
        self.assertNotEqual(nuevo, roto)
        self.assertTrue(nuevo.startswith("ORDEN PJC/1413/2026"))
        self.assertIn("DETERMINA LA APLICACIÓN", nuevo)
        self.assertFalse(tr.motivo_fragmento(nuevo))

        roto2 = "INDUSTRIA Y DE FOMENTO EMPRESARIAL"
        self.assertEqual(tr.motivo_fragmento(roto2), "cola «y de»")
        nuevo2 = tr.titular_visible(roto2, OFICIAL_27601)
        self.assertEqual(
            nuevo2,
            "LEY FORAL 18/2026, DE 23 DE NOVIEMBRE, DE INDUSTRIA Y DE FOMENTO EMPRESARIAL",
        )

    def test_fragmentos_que_empiezan_por_relativo(self):
        for h in (
            "POR EL QUE SE FIJA EL SALARIO MÍNIMO INTERPROFESIONAL PARA 2026",
            "POR LA QUE SE MODIFICA POR LA QUE SE APRUEBA EL MODELO 587",
            "PARA LA GESTIÓN AMBIENTAL DE ANDALUCÍA",
            "ACUERDO FIRMADO: POR EL QUE SE FORMALIZA LA ENCOMIENDA DE GESTIÓN AL AYUNTAMIENTO",
            "DINERO PÚBLICO PARA POR EL QUE SE APRUEBA LA CONCESIÓN DIRECTA",
            "MODIFICACIÓN DE DE JUVENTUD",
        ):
            self.assertTrue(tr.motivo_fragmento(h), h)

    def test_titulares_correctos_no_se_marcan(self):
        buenos = (
            "CAMBIAN LOS PRECIOS DEL TABACO EN LOS ESTANCOS",
            "CAMBIA LA LEY FORAL 14/2007, DEL PATRIMONIO DE NAVARRA",
            "EL CONGRESO CONVALIDA EL DECRETO DE MEDIDAS URGENTES EN MATERIA DE TRANSPORTE",
            "CORRIGEN ERRORES EN LA RESOLUCIÓN 1A0/38345/2025, POR LA QUE SE CERTIFICA LA SEGURIDAD",
            "REGISTRA Y PUBLICA EL ACUERDO POR EL QUE SE APRUEBAN LAS TABLAS SALARIALES: 17.500 EUROS",
            "SE PUBLICA EL ACUERDO DEL CONSEJO DE MINISTROS, POR EL QUE SE LIBERAN EXISTENCIAS MÍNIMAS",
            "REGISTRA Y PUBLICA EL ACTA DE LA COMISIÓN PARITARIA POR LA QUE SE ACUERDA LA APLICACIÓN",
            "RESOLUCIÓN, DE LA SECRETARÍA DE ESTADO DE INDUSTRIA, POR LA QUE SE PUBLICA LA SÉPTIMA ADENDA",
            "AUTORIDAD DEL PROFESORADO Y DE LA CONVIVENCIA ESCOLAR EN LOS CENTROS EDUCATIVOS",
            "CLIMA DE GALICIA",
            "SIMPLIFICACIÓN ADMINISTRATIVA, MERCADO ABIERTO Y CALIDAD NORMATIVA: 900.000 EUROS",
            "EL GOBIERNO EXTIENDE LA PROTECCIÓN PORTUARIA EN CEUTA A LOS BUQUES DE PASAJE",
            "NAVARRA APRUEBA UNA LEY FORAL PARA IMPULSAR SU INDUSTRIA Y EL DESARROLLO EMPRESARIAL",
        )
        for h in buenos:
            self.assertEqual(tr.motivo_fragmento(h), "", h)
            self.assertEqual(tr.titular_visible(h, "Ley 1/2026, de prueba."), h)

    def test_recorte_27598_no_queda_a_media_frase(self):
        nuevo = tr.titulo_desde_oficial(OFICIAL_27598)
        self.assertLessEqual(len(nuevo), 180)
        self.assertTrue(nuevo.endswith("…"), nuevo)
        self.assertFalse(nuevo.rstrip("…").endswith("PARA LA MEJORA"), nuevo)
        self.assertTrue(nuevo.startswith("ORDEN PJC/1413/2026"), nuevo)
        self.assertIn("REAL DECRETO 1617/2007", nuevo)
        self.assertEqual(
            nuevo,
            "ORDEN PJC/1413/2026, DE 29 DE DICIEMBRE, POR LA QUE SE DETERMINA "
            "LA APLICACIÓN DEL REAL DECRETO 1617/2007, DE 7 DE DICIEMBRE…",
        )

    def test_no_reescribe_si_no_hay_titulo_oficial(self):
        roto = "INDUSTRIA Y DE FOMENTO EMPRESARIAL"
        self.assertEqual(tr.titular_visible(roto, ""), roto)


if __name__ == "__main__":
    unittest.main()
