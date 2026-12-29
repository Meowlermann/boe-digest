"""Títulos y descripciones de /normas/ que dicen la materia. Sin red."""
import pathlib
import sys
import unittest

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import build  # noqa: E402
import referencias_boe as rb  # noqa: E402
import titulos_norma as tn  # noqa: E402

RDL_42 = ("Real Decreto-ley 42/2026, de 24 de noviembre, por el que se modifican el texto refundido "
          "de la Ley del Estatuto de los Trabajadores, aprobado por el Real Decreto Legislativo 2/2015, "
          "de 23 de octubre, y el texto refundido de la Ley del Estatuto Básico del Empleado Público, "
          "aprobado por el Real Decreto Legislativo 5/2015, de 30 de octubre, en materia de adaptación "
          "y reducción de jornada, de permisos por duelo en caso de fallecimiento, de prestación de "
          "ayuda para morir y de nacimiento y cuidado del menor.")

EN_MATERIA = [
    "Resolución de 23 de diciembre de 2025, de la Secretaría General Técnica, por la que se publica el Convenio entre la Secretaría de Estado de Seguridad y el Ayuntamiento de Bargas, en materia de seguridad.",
    "Ley 6/2025, de 11 de diciembre, de Medidas Urgentes en materia de Vivienda, Suelo y Urbanismo.",
    "Decreto-ley 8/2025, de 5 de diciembre, del Gobierno de Aragón, por el que se aprueban medidas urgentes en materia de retribuciones en el ámbito del sector público de la Comunidad Autónoma de Aragón.",
    "Real Decreto-ley 3/2026, de 3 de febrero, para la revalorización de las pensiones públicas y otras medidas urgentes en materia de Seguridad Social.",
    "Real Decreto 69/2026, de 4 de febrero, por el que se regulan aspectos organizativos en materia de bienestar y protección de los animales mantenidos con fines agrarios y para la acuicultura.",
    "Resolución de 28 de enero de 2026, de la Dirección General del Patrimonio del Estado, por la que se publica el Convenio con la Ciudad de Ceuta, en materia de contratación pública.",
]


class Titulos(unittest.TestCase):
    def test_rdl_42_dice_la_materia(self):
        t = tn.titulo_base(RDL_42)
        self.assertTrue(t.startswith("Real Decreto-ley 42/2026: "), t)
        self.assertIn("permisos por duelo en caso de fallecimiento", t)
        self.assertNotIn("texto refundido", t)
        self.assertNotIn("24 de noviembre", t)
        self.assertNotIn("…", t)

    def test_en_materia_de(self):
        esperado = ["seguridad", "Vivienda, Suelo y Urbanismo", "retribuciones",
                    "Seguridad Social", "bienestar y protección de los animales",
                    "contratación pública"]
        for titulo, frag in zip(EN_MATERIA, esperado):
            t = tn.titulo_base(titulo)
            self.assertIn(frag, t, titulo)
            self.assertNotIn("…", t)

    def test_cabecera_tipo_y_numero(self):
        self.assertEqual(tn.cabecera(RDL_42)[0], "Real Decreto-ley 42/2026")
        self.assertEqual(tn.cabecera("Orden PJC/158/2026, de 24 de febrero, por la que se manda expedir algo.")[0],
                         "Orden PJC/158/2026")
        self.assertEqual(tn.cabecera("Resolución 420/38185/2026, de 30 de marzo, de la Secretaría General Técnica, por la que se publica el Convenio.")[0],
                         "Resolución 420/38185/2026")
        self.assertEqual(
            tn.cabecera("Ley del Principado de Asturias 7/2026, de 15 de octubre, para la erradicación.")[0],
            "Ley del Principado de Asturias 7/2026")
        self.assertTrue(tn.titulo_base(
            "Ley del Principado de Asturias 7/2026, de 15 de octubre, para la erradicación de la discriminación."
        ).startswith("Ley del Principado de Asturias 7/2026: "))

    def test_resolucion_sin_numero_usa_el_tipo(self):
        t = tn.titulo_base("Resolución de 2 de diciembre de 2026, de la Subsecretaría, por la que se publica el Convenio con la Fundación Amigos del Museo del Prado.")
        self.assertEqual(t, "Resolución: Convenio con la Fundación Amigos del Museo del Prado")

    def test_no_parte_por_sobre_interno(self):
        t = ("Resolución de 17 de diciembre de 2025, de la Dirección General de Seguridad Jurídica y Fe Pública, "
             "en el recurso interpuesto contra la negativa del registrador de la propiedad de Mula a inscribir "
             "la constitución de un derecho de arrendamiento sobre parte de finca, previa aceptación.")
        d = tn.descripcion(t, "")
        self.assertTrue(d.startswith("En el recurso interpuesto"), d)

    def test_no_acaba_en_conector(self):
        for titulo in EN_MATERIA + [RDL_42,
                "Resolución 420/38017/2026, de 13 de enero, de la Secretaría General Técnica, por la que se publica la segunda Adenda de modificación del Convenio con la Comunidad de Madrid, en materia de asistencia sanitaria y para la realización de determinadas actuaciones."]:
            t = tn.titulo_base(titulo)
            self.assertNotIn(t.split()[-1].lower(), tn.FINALES_MALOS, t)

    def test_crea_y_regula(self):
        t = tn.titulo_base("Real Decreto 589/2026, de 15 de julio, por el que se crea y regula el Comité Organizador de «España País Invitado en la Hannover Messe 2027».")
        self.assertIn("crea y regula", t)

    def test_correccion_de_errores_toma_la_norma_corregida(self):
        t = tn.titulo_base("Resolución de 17 de marzo de 2026, de la Dirección General de Seguridad Jurídica y Fe Pública, por la que se corrigen errores en la de 12 de febrero de 2026, por la que se inscribe en el Registro de Fundaciones la Fundación Colegios Franciscanos Tor.")
        self.assertIn("Registro de Fundaciones", t)
        self.assertFalse(t.endswith("por la"), t)


class Descripciones(unittest.TestCase):
    def test_rdl_42_empieza_por_la_materia(self):
        d = tn.descripcion(RDL_42, build.frase_datos_clave({
            "vigor": "el día siguiente al de su publicación en el «Boletín Oficial del Estado»",
            "aplica_desde": "1 de marzo de 2027"}))
        self.assertTrue(d.startswith("En materia de adaptación y reducción de jornada"), d)
        self.assertIn("permisos por duelo en caso de fallecimiento", d)
        self.assertLessEqual(len(d), 155)
        self.assertNotIn("…", d)
        self.assertFalse(d.rstrip(".").endswith("nacimiento"), d)

    def test_objeto_antes_de_datos_clave(self):
        d = tn.descripcion("Orden SND/1562/2025, de 22 de diciembre, por la que se regula la composición, funciones y régimen de funcionamiento del Comité.",
                           "Datos clave: entra en vigor al día siguiente de publicarse.")
        self.assertTrue(d.startswith("Regula la composición"), d)
        self.assertIn("Datos clave:", d)
        self.assertLess(d.index("Regula"), d.index("Datos clave:"))
        self.assertLessEqual(len(d), 155)


class Desempate(unittest.TestCase):
    def test_titulos_repetidos_llevan_el_identificador(self):
        dias = [{"id": "2026-12-02", "boe": {"stories": [
            {"ref": "BOE-A-2026-1", "titulo_oficial": "Resolución de 2 de diciembre de 2026, de la Subsecretaría, por la que se publica el Convenio con el Ayuntamiento de Covaleda, para el desarrollo del programa."},
            {"ref": "BOE-A-2026-2", "titulo_oficial": "Resolución de 2 de diciembre de 2026, de la Subsecretaría, por la que se publica el Convenio con el Ayuntamiento de Covaleda, para el desarrollo del programa."},
            {"ref": "BOE-A-2026-3", "titulo_oficial": RDL_42},
        ]}}]
        t = build.titulos_seo_normas(dias, dias)
        self.assertEqual(t["BOE-A-2026-1"], "Resolución: Convenio con el Ayuntamiento de Covaleda (BOE-A-2026-1) | La Tercera Cámara")
        self.assertEqual(t["BOE-A-2026-2"], "Resolución: Convenio con el Ayuntamiento de Covaleda (BOE-A-2026-2) | La Tercera Cámara")
        self.assertNotIn("(BOE-A-2026-3)", t["BOE-A-2026-3"])
        self.assertEqual(len(set(t.values())), 3)


class Materias(unittest.TestCase):
    def test_extrae_materias_del_analisis_html(self):
        fix = RAIZ / "tests" / "referencias_boe" / "BOE-A-2026-24700.html"
        r = rb.extraer(fix.read_bytes(), "BOE-A-2026-24700")
        self.assertEqual(r["materias"][:3], ["Estatuto de los Trabajadores", "Familia", "Funcionarios públicos"])
        self.assertIn("Trabajo", r["materias"])

    def test_linea_solo_si_hay_materias(self):
        self.assertEqual(build.linea_materias_boe({"ref": "BOE-A-2026-1"}), "")
        linea = build.linea_materias_boe({"materias_boe": ["Familia", "Trabajo"]})
        self.assertIn("Materias de la norma:", linea)
        self.assertIn("Familia · Trabajo", linea)
        self.assertEqual(build.linea_materias_boe({"referencias": {"anteriores": [], "posteriores": [], "materias": ["Sanidad"]}}).count("Sanidad"), 1)


if __name__ == "__main__":
    unittest.main()
