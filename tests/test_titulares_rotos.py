import json
import unittest
from pathlib import Path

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
            "LEY FORAL 18/2026, DE INDUSTRIA Y DE FOMENTO EMPRESARIAL",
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
            "ORDEN PJC/1413/2026, POR LA QUE SE DETERMINA LA APLICACIÓN "
            "DEL REAL DECRETO 1617/2007…",
        )


    def test_asuntos_2621_1034_27598_3815(self):
        o2621 = (
            "Orden HAC/56/2026, de 22 de enero, por la que se modifica la Orden "
            "HFP/826/2022, de 30 de agosto, por la que se aprueba el modelo 587 "
            "«Impuesto sobre los Gases Fluorados de Efecto Invernadero. Autoliquidación» "
            "y el modelo A23 «Impuesto sobre los Gases Fluorados de Efecto Invernadero. "
            "Solicitud de devolución», se determinan la forma y procedimiento para la "
            "presentación de los mismos, y se regulan la inscripción en el Registro "
            "territorial y la llevanza de la contabilidad de existencias."
        )
        n2621 = tr.titulo_desde_oficial(o2621)
        self.assertIn("ORDEN HAC/56/2026", n2621)
        self.assertIn("MODELO 587", n2621)
        self.assertIn("SE MODIFICA", n2621)
        self.assertEqual(
            n2621,
            "ORDEN HAC/56/2026, POR LA QUE SE MODIFICA LA ORDEN HFP/826/2022, "
            "POR LA QUE SE APRUEBA EL MODELO 587…",
        )

        o1034 = (
            "Resolución 1A0/38005/2025, de 22 de diciembre, del Centro Criptológico "
            "Nacional, por la que se certifica la seguridad del producto «WSO2 Identity "
            "Server v7.0.0, update level 126», solicitado por WSO2 LLC."
        )
        n1034 = tr.titulo_desde_oficial(o1034)
        self.assertFalse(n1034.endswith("…"), n1034)
        self.assertIn("WSO2 IDENTITY SERVER", n1034)
        self.assertIn("SOLICITADO POR WSO2 LLC", n1034)

        n27598 = tr.titulo_desde_oficial(OFICIAL_27598)
        self.assertIn("APLICACIÓN", n27598)
        self.assertTrue(n27598.endswith("…"))

        o3815 = (
            "Real Decreto 126/2026, de 18 de febrero, por el que se fija el salario "
            "mínimo interprofesional para 2026."
        )
        n3815 = tr.titulo_desde_oficial(o3815)
        self.assertEqual(
            n3815,
            "REAL DECRETO 126/2026, POR EL QUE SE FIJA EL SALARIO MÍNIMO INTERPROFESIONAL PARA 2026",
        )

    def test_cadena_de_modificacion_conserva_se_modifica(self):
        casos = {
            "2621": (
                'Orden HAC/56/2026, de 22 de enero, por la que se modifica la Orden HFP/826/2022, de 30 de agosto, por la que se aprueba el modelo 587 «Impuesto sobre los Gases Fluorados de Efecto Invernadero. Autoliquidación» y el modelo A23 «Impuesto sobre los Gases Fluorados de Efecto Invernadero. Solicitud de devolución», se determinan la forma y procedimiento para la presentación de los mismos, y se regulan la inscripción en el Registro territorial y la llevanza de la contabilidad de existencias.',
                'ORDEN HAC/56/2026, POR LA QUE SE MODIFICA LA ORDEN HFP/826/2022, POR LA QUE SE APRUEBA EL MODELO 587…',
            ),
            "326": (
                'Orden TES/1582/2025, de 30 de diciembre, por la que se modifica la Orden TMS/368/2019, de 28 de marzo, por la que se desarrolla el Real Decreto 694/2017, de 3 de julio, por el que se desarrolla la Ley 30/2015, de 9 de septiembre, por la que se regula el Sistema de Formación Profesional para el Empleo en el ámbito laboral, en relación con la oferta formativa de las administraciones competentes y su financiación, y se establecen las bases reguladoras para la concesión de subvenciones públicas destinadas a su financiación.',
                'ORDEN TES/1582/2025, POR LA QUE SE MODIFICA LA ORDEN TMS/368/2019, POR LA QUE SE DESARROLLA EL REAL DECRETO 694/2017…',
            ),
            "4380": (
                'Real Decreto 149/2026, de 25 de febrero, por el que se modifica el Real Decreto 535/2025, de 24 de junio, por el que se establecen las bases reguladoras para la concesión directa de ayudas a proyectos españoles por su participación en el esquema «Subasta como Servicio» del Banco Europeo del Hidrógeno, seleccionados por la Agencia Ejecutiva Europea de Clima, Infraestructuras y Medio Ambiente (CINEA), y se aprueba la primera convocatoria dentro del Plan de Recuperación, Transformación y Resiliencia, financiado por la Unión Europea-Next Generation EU.',
                'REAL DECRETO 149/2026, POR EL QUE SE MODIFICA EL REAL DECRETO 535/2025, POR EL QUE SE ESTABLECEN LAS BASES…',
            ),
            "2144": (
                'Real Decreto 56/2026, de 28 de enero, por el que se modifica el Real Decreto 988/2021, de 16 de noviembre, por el que se aprueba la concesión directa de ayudas a las comunidades autónomas y a las ciudades de Ceuta y Melilla para la ejecución de diversas acciones de refuerzo de la conectividad en polígonos industriales y centros logísticos, en el marco del Plan de Recuperación, Transformación y Resiliencia, para su adaptación a la Adenda al Plan de Recuperación, Transformación y Resiliencia de Apoyo a la Recuperación y Resiliencia en respuesta a desastres naturales (Programa UNICO-Industria y empresas).',
                'REAL DECRETO 56/2026, POR EL QUE SE MODIFICA EL REAL DECRETO 988/2021, POR EL QUE SE APRUEBA LA CONCESIÓN…',
            ),
            "2146": (
                'Real Decreto 58/2026, de 28 de enero, por el que se modifica el Real Decreto 990/2021, de 16 de noviembre, por el que se aprueba la concesión directa de ayudas a las comunidades autónomas y a las ciudades de Ceuta y Melilla para la ejecución de diversas actuaciones de mejora de las infraestructuras de telecomunicaciones en edificios, en el marco del Plan de Recuperación, Transformación y Resiliencia, para su adaptación a la Adenda al Plan de Recuperación, Transformación y Resiliencia de Apoyo a la Recuperación y Resiliencia en respuesta a desastres naturales (Programa UNICO-Edificios).',
                'REAL DECRETO 58/2026, POR EL QUE SE MODIFICA EL REAL DECRETO 990/2021, POR EL QUE SE APRUEBA LA CONCESIÓN…',
            ),
        }
        for ref, (oficial, esperado) in casos.items():
            with self.subTest(ref=ref):
                titular = tr.titular_visible("POR LA QUE SE APRUEBA", oficial)
                self.comprobar_modificacion(oficial, titular)
                self.assertEqual(titular, esperado)
                self.assertLessEqual(len(titular), 120)
                # Solo texto literal del título oficial, sin las fechas de norma.
                literal = tr._sin_fechas_de_norma(" ".join(oficial.split()).strip().rstrip("."))
                self.assertTrue(literal.upper().startswith(titular.rstrip("…")))

    def comprobar_modificacion(self, oficial, titular):
        bajo = oficial.lower()
        if any(x in bajo for x in ("se modifica", "se modifican", "modificación")):
            self.assertTrue(
                "modifica" in titular.lower() or "modificación" in titular.lower(),
                f"{titular} <- {oficial}",
            )

    def test_invariante_plural_y_sustantivo_modificacion(self):
        for oficial in (
            "Orden HAC/1/2026, de 1 de enero, por la que se modifican la Orden HAC/2/2025, "
            "de 2 de enero, por la que se aprueba el modelo 100, y la Orden HAC/3/2025, "
            "de 3 de enero, por la que se regula el impuesto correspondiente.",
            "Ley 1/2026, de 1 de enero, de modificación de la Ley 2/2020, de 2 de enero, "
            "de protección del medio ambiente y de conservación de los espacios naturales "
            "y de la biodiversidad en todo el territorio nacional.",
        ):
            with self.subTest(oficial=oficial):
                self.comprobar_modificacion(oficial, tr.titular_visible("POR LA QUE SE APRUEBA", oficial))

    def test_lista_cerrada_de_verbos_adicionales(self):
        esperados = (
            "suspende", "suspenden", "deja sin efecto", "dejan sin efecto",
            "declara", "declaran", "dispone", "disponen", "acuerda", "acuerdan",
            "autoriza", "autorizan", "nombra", "nombran", "convoca", "convocan",
            "publica", "publican", "corrige", "corrigen", "deroga", "derogan",
        )
        self.assertEqual(tr.VERBOS_ASUNTO_ADICIONALES, esperados)
        for verbo in esperados:
            for forma in (verbo, "se " + verbo):
                with self.subTest(forma=forma):
                    inicio = f"Orden ABC/1/2026, por la que en este acto {forma} la licencia"
                    oficial = inicio + (
                        " correspondiente a las empresas del sector energético nacional, "
                        "para el ejercicio de actividades adicionales durante varios años "
                        "en todo el territorio."
                    )
                    self.assertGreater(len(oficial), 140)
                    fin = tr._fin_del_asunto(oficial)
                    self.assertEqual(oficial[:fin], inicio)
                    self.assertTrue(tr.titulo_desde_oficial(oficial).endswith("…"))
        desconocido = (
            "Orden ABC/1/2026, por la que transfiere la licencia correspondiente "
            "a las empresas del sector energético nacional para desarrollar "
            "actividades adicionales durante varios años en todo el territorio."
        )
        self.assertEqual(tr._fin_del_asunto(desconocido), len(desconocido))

    def caso_historico(self, numero):
        ruta = Path(__file__).parent / "referencias_boe" / "titulares_sustituidos_195.json"
        casos = json.loads(ruta.read_text(encoding="utf-8"))
        return next(c for c in casos if c["ref"] == f"BOE-A-2026-{numero}")

    def test_7124_quita_fecha_y_organo_sin_perder_modificacion(self):
        c = self.caso_historico(7124)
        h = tr.titular_visible(c["antes"], c["oficial"])
        self.assertEqual(
            h,
            "RESOLUCIÓN, POR LA QUE SE ORDENA LA PUBLICACIÓN DEL ACUERDO DE CONVALIDACIÓN "
            "DEL REAL DECRETO-LEY 6/2026, POR EL QUE SE MODIFICA LA LEY 20/2022…",
        )
        self.comprobar_modificacion(c["oficial"], h)
        self.assertTrue(tr.detalle_titulo(c["oficial"])["excepcion"])

    def test_26658_quita_organo_y_conserva_modificacion(self):
        c = self.caso_historico(26658)
        h = tr.titular_visible(c["antes"], c["oficial"])
        self.assertEqual(
            h,
            "RESOLUCIÓN, POR LA QUE SE MODIFICAN PARCIALMENTE LOS ANEXOS I, II Y III "
            "DE LA ORDEN APA/2442/2006, POR LA QUE SE ESTABLECEN MEDIDAS…",
        )
        self.assertLessEqual(len(h), 140)

    def test_4276_conserva_organo_porque_cabe_tras_quitar_fecha(self):
        c = self.caso_historico(4276)
        detalle = tr.detalle_titulo(c["oficial"])
        self.assertEqual(detalle["etapa"], "a2")
        self.assertEqual(
            detalle["titular"],
            "RESOLUCIÓN DE LA UNIVERSIDAD DE JAÉN, POR LA QUE SE CORRIGEN ERRORES EN LA "
            "DE 1 DE DICIEMBRE DE 2025, POR LA QUE SE PUBLICA LA MODIFICACIÓN…",
        )
        self.assertLessEqual(len(detalle["titular"]), 140)

    def test_4159_no_corta_antes_de_suspende_la_inscripcion(self):
        c = self.caso_historico(4159)
        h = tr.titular_visible(c["antes"], c["oficial"])
        self.assertTrue(h.startswith("RESOLUCIÓN, EN EL RECURSO INTERPUESTO"))
        self.assertTrue(h.endswith("SUSPENDE LA INSCRIPCIÓN…"), h)
        detalle = tr.detalle_titulo(c["oficial"])
        self.assertEqual(detalle["etapa"], "a3")
        self.assertIn("Excepción documentada", detalle["excepcion"])

    def test_conserva_organo_si_cabe_desde_el_primer_paso(self):
        oficial = (
            "Resolución de 9 de febrero de 2026, de la Secretaría General Técnica, "
            "por la que se aprueba el plan de ayudas."
        )
        detalle = tr.detalle_titulo(oficial)
        self.assertEqual(detalle["etapa"], "a1")
        self.assertEqual(detalle["titular"], oficial.rstrip(".").upper())

        oficial2 = (
            "Resolución 160/38030/2026, de 27 de enero, de la Jefatura de Enseñanza "
            "de la Guardia Civil, por la que se emplaza a las personas interesadas "
            "en el recurso contencioso-administrativo 698/2025, interpuesto ante el "
            "Tribunal Superior de Justicia de Extremadura."
        )
        detalle2 = tr.detalle_titulo(oficial2)
        self.assertIn("JEFATURA DE ENSEÑANZA DE LA GUARDIA CIVIL", detalle2["titular"])

    def test_quita_fecha_inicial_de_resolucion_acuerdo_e_instruccion(self):
        for tipo in ("Resolución", "Acuerdo", "Instrucción"):
            with self.subTest(tipo=tipo):
                oficial = f"{tipo} de 26 de marzo de 2026, del Consejo de Ministros, por la que se aprueba el plan."
                self.assertEqual(
                    tr._sin_fecha_acto(oficial),
                    f"{tipo} del Consejo de Ministros, por la que se aprueba el plan.",
                )

    def test_invariantes_195_titulares_sustituidos(self):
        ruta = Path(__file__).parent / "referencias_boe" / "titulares_sustituidos_195.json"
        casos = json.loads(ruta.read_text(encoding="utf-8"))
        self.assertEqual(len(casos), 195)
        excepciones = []
        for c in casos:
            with self.subTest(ref=c["ref"]):
                titular = tr.titular_visible(c["antes"], c["oficial"])
                self.assertNotEqual(titular, c["antes"])
                self.comprobar_modificacion(c["oficial"], titular)
                detalle = tr.detalle_titulo(c["oficial"])
                self.assertTrue(tr._contiene_asunto(detalle["texto"], titular), titular)
                if detalle["etapa"] == "a1":
                    self.assertEqual(detalle["texto"], tr._preparar_etapas(c["oficial"])[0][1])
                if len(titular) > 140:
                    self.assertEqual(detalle["etapa"], "a3")
                    self.assertTrue(detalle["excepcion"])
                    excepciones.append(c["ref"])
                else:
                    self.assertFalse(detalle["excepcion"])
                # Una etapa anterior solo se descarta si no cabía.
                for etapa, texto in tr._preparar_etapas(c["oficial"]):
                    if etapa == detalle["etapa"]:
                        break
                    anterior = tr._recortar_con_asunto(texto)
                    self.assertFalse(tr._cabe(texto, anterior, c["oficial"]), (c["ref"], etapa))
        self.assertEqual(
            sorted(set(excepciones)),
            sorted(["BOE-A-2026-26786", "BOE-A-2026-7124", "BOE-A-2026-4266",
                    "BOE-A-2026-4159", "BOE-A-2026-1033", "BOE-A-2026-1034"]),
        )

    def test_no_reescribe_si_no_hay_titulo_oficial(self):
        roto = "INDUSTRIA Y DE FOMENTO EMPRESARIAL"
        self.assertEqual(tr.titular_visible(roto, ""), roto)


if __name__ == "__main__":
    unittest.main()
