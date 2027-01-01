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

    def test_4159_recorte_alternativo_en_ultimo_limite(self):
        oficial = 'Resolución de 22 de octubre de 2025, de la Dirección General de Seguridad Jurídica y Fe Pública, en el recurso interpuesto contra la calificación realizada por el registrador de la propiedad de San Cristóbal de La Laguna n.º 2-Área Metropolitana de Santa Cruz de Tenerife, por la que en un procedimiento administrativo de expropiación forzosa con solicitud de inmatriculación de una finca en favor del Cabildo Insular de Tenerife suspende la inscripción del acta de ocupación y pago por el defecto subsanable consistente en la no constancia del número de identificación fiscal o número de identificación de extranjero de todos los intervinientes.'
        nuevo = tr.titular_visible(
            "EN UN PROCEDIMIENTO ADMINISTRATIVO DE EXPROPIACIÓN FORZOSA CON SOLICITUD",
            oficial,
        )
        self.assertEqual(
            nuevo,
            "RESOLUCIÓN DE 22 DE OCTUBRE DE 2025, DE LA DIRECCIÓN GENERAL DE "
            "SEGURIDAD JURÍDICA Y FE PÚBLICA…",
        )
        self.assertEqual(len(nuevo), 96)

    def test_recorte_alternativo_conserva_primera_clausula(self):
        oficial = (
            "Orden ABC/12/2026, de 1 de enero, del Ministerio de Industria, "
            "transfiere distintas competencias relacionadas con la gestión "
            "de la Ley 3/2020 para las comunidades autónomas y otras entidades "
            "durante los próximos ejercicios presupuestarios."
        )
        nuevo = tr.titulo_desde_oficial(oficial)
        self.assertTrue(nuevo.startswith("ORDEN ABC/12/2026, DEL MINISTERIO DE INDUSTRIA"))
        self.assertTrue(nuevo.endswith("…"))
        self.assertLessEqual(len(nuevo), 120)

        antes_ley = (
            "Orden ABC/12/2026, del Ministerio de Industria, transfiere competencias "
            "de la Ley 3/2020 para garantizar la prestación de servicios públicos "
            "adicionales a todas las entidades locales y administraciones territoriales."
        )
        self.assertEqual(
            tr.titulo_desde_oficial(antes_ley),
            "ORDEN ABC/12/2026, DEL MINISTERIO DE INDUSTRIA, TRANSFIERE COMPETENCIAS "
            "DE LA LEY 3/2020…",
        )

        corto_ley = (
            "Orden ABC/12/2026, del Ministerio de Industria, transfiere determinadas "
            "competencias administrativas autonómicas de la Ley 3/2020 "
            "a organizaciones empresariales encargadas de prestar servicios públicos "
            "durante sucesivos ejercicios."
        )
        nuevo = tr.titulo_desde_oficial(corto_ley)
        self.assertTrue(nuevo.startswith("ORDEN ABC/12/2026, DEL MINISTERIO DE INDUSTRIA"))
        self.assertLessEqual(len(nuevo), 141)

    def comprobar_longitud(self, oficial, titular, ref=""):
        if len(titular) <= 141:
            return
        # Única excepción admitida de origen: quedan como máximo 32 caracteres
        # después de un corte tardío, como en 1034.
        if (
            not titular.endswith("…")
            and tr.es_excepcion_longitud(oficial, titular)
        ):
            return
        # Conflicto independiente: la palabra de modificación está más allá
        # del carácter 140 y ningún prefijo literal puede cumplir ambos límites.
        if ref in {"BOE-A-2026-26658", "BOE-A-2026-7124", "BOE-A-2026-4276"}:
            self.assertTrue(tr.conflicto_modificacion_longitud(oficial), ref)
            return
        self.fail(f"{ref}: {len(titular)} caracteres: {titular}")

    def test_invariantes_195_titulares_sustituidos(self):
        ruta = Path(__file__).parent / "referencias_boe" / "titulares_sustituidos_195.json"
        casos = json.loads(ruta.read_text(encoding="utf-8"))
        self.assertEqual(len(casos), 195)
        largos = []
        for c in casos:
            with self.subTest(ref=c["ref"]):
                titular = tr.titular_visible(c["antes"], c["oficial"])
                self.assertNotEqual(titular, c["antes"])
                self.comprobar_modificacion(c["oficial"], titular)
                self.comprobar_longitud(c["oficial"], titular, c["ref"])
                if len(titular) > 141:
                    largos.append((c["ref"], len(titular)))
        self.assertEqual(
            sorted(ref for ref, _ in largos),
            sorted(["BOE-A-2026-26658", "BOE-A-2026-7124", "BOE-A-2026-4276", "BOE-A-2026-1034"]),
        )

    def test_invariante_longitud_y_excepcion_1034(self):
        oficial = 'Resolución 1A0/38005/2025, de 22 de diciembre, del Centro Criptológico Nacional, por la que se certifica la seguridad del producto «WSO2 Identity Server v7.0.0, update level 126», solicitado por WSO2 LLC.'
        titular = tr.titulo_desde_oficial(oficial)
        self.assertEqual(len(titular), 183)
        self.assertTrue(tr.es_excepcion_longitud(oficial, titular))
        self.comprobar_longitud(oficial, titular)
        sin_limites = "Orden ABC/1/2026, del Ministerio de Industria, " + " ".join(
            ["transferencia"] * 20
        )
        self.comprobar_longitud(sin_limites, tr.titulo_desde_oficial(sin_limites))

    def test_no_reescribe_si_no_hay_titulo_oficial(self):
        roto = "INDUSTRIA Y DE FOMENTO EMPRESARIAL"
        self.assertEqual(tr.titular_visible(roto, ""), roto)


if __name__ == "__main__":
    unittest.main()
