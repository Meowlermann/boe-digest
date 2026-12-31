"""PR-E2: campos_estado() determinista, fichas propias /empleo/BOE-A-*.html,
enlazado interno (hub, provincias, organismos, RSS) y sitemap-empleo.xml. Sin red."""
import pathlib
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

import empleo as em  # noqa: E402
import empleo_campos as ec  # noqa: E402
import sitemap as sm  # noqa: E402
from test_empleo import h_prueba  # noqa: E402

NOINDEX = '<meta name="robots" content="noindex, follow">'
SITIO = "https://terceracamara.es/"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class TestCamposEstado(unittest.TestCase):
    def test_convocatoria_age_unica_y_clara(self):
        tit = ("Resolución de 16 de diciembre de 2026, de la Subsecretaría, por la que se convoca "
               "proceso selectivo para ingreso, por el sistema general de acceso libre, en el Cuerpo "
               "Especial de Instituciones Penitenciarias.")
        txt = (
            "2.1 Se convoca proceso selectivo para cubrir 126 plazas del Cuerpo Especial de Instituciones "
            "Penitenciarias, Subgrupo A2 (Código 0913) por el sistema general de acceso libre.\n"
            "6.1 El proceso selectivo se realizará mediante el sistema de oposición."
        )
        c = ec.campos_estado(txt, tit)
        self.assertEqual(c["cuerpo"], "Cuerpo Especial de Instituciones Penitenciarias")
        self.assertEqual(c["grupo"], "A2")
        self.assertEqual(c["plazas"], 126)
        self.assertEqual(c["sistema"], "Oposición")
        self.assertEqual(c["turnos"], {"libre": 126})

    def test_dual_turno_suma_plazas_y_omite_sistema_mixto(self):
        tit = ("Resolución de 11 de diciembre de 2026, de la Subsecretaría, por la que se convoca "
               "proceso selectivo para ingreso, por el sistema general de acceso libre y promoción "
               "interna, en la Escala de Titulados Superiores del INSST.")
        txt = (
            "2.2 En concreto, se convoca proceso selectivo para cubrir 72 plazas de acceso libre, "
            "y 25 por promoción interna, Escala de Titulados Superiores del INSST, código 6305.\n"
            "3.9 Requisitos de promoción interna:\n"
            "a) De los cuerpos o escalas de la Administración General del Estado del subgrupo A2.\n"
            "6.1 El proceso selectivo se realizará mediante el sistema de oposición para las personas "
            "aspirantes que se presenten por el turno de acceso libre, y mediante el sistema de "
            "concurso–oposición para aquellas que lo hagan por el turno de acceso por promoción interna."
        )
        c = ec.campos_estado(txt, tit)
        self.assertEqual(c["plazas"], 97)
        self.assertEqual(c["turnos"], {"libre": 72, "promocion interna": 25})
        self.assertNotIn("grupo", c)
        self.assertNotIn("sistema", c)

    def test_oep_no_se_confunde_con_plazas_convocadas(self):
        tit = ("Resolución de 15 de diciembre de 2026, de la Dirección General de Administración Local, "
               "por la que se convoca proceso de selección para acceder a la Escala de funcionarios "
               "de administración local con habilitación de carácter nacional, Subescala de Secretaría.")
        txt = (
            "Mediante el Acuerdo GOV/118/2026, que aprueba la oferta de empleo público para el año 2026 "
            "de 540 plazas de la escala de funcionarios de Administración local.\n"
            "Primero. Se publicará en el DOGC la resolución por la que se convoca el proceso."
        )
        c = ec.campos_estado(txt, tit)
        self.assertNotIn("plazas", c)
        self.assertNotIn("grupo", c)
        self.assertIn("Escala de funcionarios", c["cuerpo"])

    def test_chips_turno_sin_cifra_no_pinta_none(self):
        r = {"dept": "MINISTERIO DE SANIDAD", "tipo": "convocatoria",
             "titulo": "Resolución por la que se convoca proceso selectivo, por el sistema general de acceso libre, en el Cuerpo X."}
        ch = ec.chips(r)
        self.assertEqual(ch, ["Turno libre"])
        self.assertNotIn("None", " ".join(ch))

    def test_autonomicas_separadas_de_estado(self):
        for dept in ("COMUNIDAD AUTÓNOMA DE CATALUÑA", "COMUNITAT VALENCIANA",
                     "COMUNIDAD AUTÓNOMA DEL PAÍS VASCO", "COMUNIDAD DE MADRID"):
            self.assertEqual(ec.familia({"dept": dept, "tipo": "convocatoria"}), "autonomica")
        self.assertEqual(ec.familia({"dept": "MINISTERIO DEL INTERIOR", "tipo": "convocatoria"}), "estado")
        self.assertEqual(ec.familia({"dept": "UNIVERSIDADES", "tipo": "convocatoria"}), "universidad")

    def test_plazo_en_letra_tras_base_numerada_sin_calcular_fecha(self):
        txt = (
            "3.1 La solicitud se presentará adjuntando la documentación acreditativa en el formato que se indique. "
            "3.2 Las solicitudes se presentarán en el plazo de veinte días hábiles, contados a partir del "
            "siguiente al de la publicación de la presente convocatoria en el «Boletín Oficial del Estado» "
            "a través de la aplicación indicada en el apartado 3.1."
        )
        pl = em.plazo_literal(txt)
        self.assertIsNotNone(pl)
        llano = ec.plazo_llano(pl)
        self.assertEqual(llano, "20 días hábiles desde el día siguiente a su publicación en el BOE")
        self.assertNotRegex(llano.lower(), r"cierra|hasta el \d|quedan")

    def test_cupo_reserva_omite_turno_parcial(self):
        txt = (
            "Este Rectorado ha resuelto convocar concurso de acceso por turno libre y cupo de reserva "
            "del 15% para investigadores de excelencia con acreditación I3/R3 para la provisión de plazas."
        )
        tit = "Resolución de 14 de diciembre de 2026, de la Universidad de Oviedo, por la que se convoca concurso de acceso a plazas de cuerpos docentes universitarios."
        self.assertEqual(em.turno_literal(txt), "")
        c = ec.campos_estado(txt, tit)
        self.assertNotIn("turnos", c)

    def test_contraccion_de_organismo(self):
        self.assertEqual(em._de_organismo("Ministerio del Interior"), "del Ministerio del Interior")
        self.assertEqual(em._de_organismo("Universidad de Oviedo"), "de la Universidad de Oviedo")
        self.assertEqual(em._de_organismo("Cortes Generales"), "de las Cortes Generales")
        self.assertEqual(em._de_organismo("Comunidad Autónoma de Cataluña"), "de la Comunidad Autónoma de Cataluña")

    def test_varios_subgrupos_en_una_clausula(self):
        tit = ("Resolución de 5 de noviembre de 2026, por la que se publica la convocatoria del proceso "
               "excepcional de estabilización para turno de reserva por discapacidad en los Cuerpos "
               "de Profesores de Enseñanza Secundaria y de Maestros.")
        txt = (
            "En ejecución de sentencia, se convocan 222 plazas para el turno de discapacidad, "
            "que corresponden al Grupo A subgrupo A1 (Cuerpo de Profesores) y A2 (Cuerpo de Maestros)."
        )
        c = ec.campos_estado(txt, tit)
        self.assertEqual(c["grupo"], "A1, A2")
        self.assertEqual(c["plazas"], 222)
        self.assertEqual(c["turnos"], {"discapacidad": 222})

    def test_plazas_ambiguas_se_omiten(self):
        tit = "Resolución por la que se convocan procesos selectivos en Cuerpos de la AGE."
        txt = (
            "2.1 Se convoca proceso selectivo para cubrir 10 plazas en el anexo I.\n"
            "2.2 Se convoca proceso selectivo para cubrir 25 plazas en el anexo II."
        )
        c = ec.campos_estado(txt, tit)
        self.assertNotIn("plazas", c)

    def test_lectura_selectiva_no_toca_local_ni_provision(self):
        self.assertEqual(em.LECTURA, 4)
        self.assertGreater(em.LECTURA_ESTADO, em.LECTURA)
        self.assertTrue(em.al_dia({"leido": em.LECTURA, "dept": em.DEPT_LOCAL, "tipo": "convocatoria"}))
        self.assertTrue(em.al_dia({"leido": em.LECTURA, "dept": "MINISTERIO DE HACIENDA", "tipo": "provision"}))
        self.assertFalse(em.al_dia({"leido": em.LECTURA, "dept": "MINISTERIO DE HACIENDA", "tipo": "convocatoria"}))
        self.assertFalse(em.al_dia({"leido": em.LECTURA, "dept": em.DEPT_UNIV, "tipo": "convocatoria"}))
        self.assertTrue(em.al_dia({"leido": em.LECTURA_ESTADO, "dept": "MINISTERIO DE HACIENDA", "tipo": "convocatoria"}))
        self.assertTrue(em.al_dia({"leido": em.LECTURA_ESTADO, "dept": em.DEPT_UNIV, "tipo": "convocatoria"}))


class TestFichasPropiasYEnlaces(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.carpeta = pathlib.Path(self.tmp.name) / "empleo"
        self.estado = {
            "version": 1,
            "dias": {"2026-12-22": {"incluidos": 5}},
            "registros": {
                "BOE-A-2026-26508": {
                    "id": "BOE-A-2026-26508",
                    "fecha": "2026-12-18",
                    "tipo": "convocatoria",
                    "dept": "MINISTERIO DEL INTERIOR",
                    "prov": ["madrid"],
                    "titulo": ("Resolución de 16 de diciembre de 2026, de la Subsecretaría, por la que se "
                               "convoca proceso selectivo para ingreso, por el sistema general de acceso libre, "
                               "en el Cuerpo Especial de Instituciones Penitenciarias."),
                    "plazo": ("El plazo de presentación de solicitudes será de veinte días hábiles contados "
                              "a partir del día siguiente al de la publicación de esta convocatoria en el "
                              "«Boletín Oficial del Estado»."),
                    "proc": "Oposición",
                    "leido": em.LECTURA_ESTADO,
                    "campos": {
                        "cuerpo": "Cuerpo Especial de Instituciones Penitenciarias",
                        "grupo": "A2",
                        "plazas": 126,
                        "sistema": "Oposición",
                        "turnos": {"libre": 126},
                    },
                },
                "BOE-A-2026-26852": {
                    "id": "BOE-A-2026-26852",
                    "fecha": "2026-12-22",
                    "tipo": "convocatoria",
                    "dept": "UNIVERSIDADES",
                    "prov": ["asturias"],
                    "titulo": ("Resolución de 14 de diciembre de 2026, de la Universidad de Oviedo, por la que "
                               "se convoca concurso de acceso a plazas de cuerpos docentes universitarios."),
                    "proc": "Concurso",
                    "leido": em.LECTURA_ESTADO,
                    "campos": {"cuerpo": "Concurso de acceso a plazas de cuerpos docentes universitarios",
                               "sistema": "Concurso"},
                },
                "BOE-A-2026-26853": {
                    "id": "BOE-A-2026-26853",
                    "fecha": "2026-12-22",
                    "tipo": "convocatoria",
                    "dept": "UNIVERSIDADES",
                    "prov": ["malaga"],
                    "titulo": ("Resolución de 16 de diciembre de 2026, de la Universidad de Málaga, por la que "
                               "se modifica la composición de la comisión evaluadora."),
                    "no_oferta": "modificacion",
                },
                "BOE-A-2026-26900": {
                    "id": "BOE-A-2026-26900",
                    "fecha": "2026-12-22",
                    "tipo": "convocatoria",
                    "dept": "ADMINISTRACIÓN LOCAL",
                    "prov": ["madrid"],
                    "titulo": ("Resolución de 10 de diciembre de 2026, del Ayuntamiento de Alcalá (Madrid), "
                               "referente a la convocatoria para proveer una plaza."),
                },
                "BOE-A-2026-26901": {
                    "id": "BOE-A-2026-26901",
                    "fecha": "2026-12-22",
                    "tipo": "provision",
                    "dept": "MINISTERIO DE HACIENDA",
                    "prov": ["madrid"],
                    "titulo": "Resolución por la que se convoca concurso general de provisión de puestos.",
                },
            },
        }

    def tearDown(self):
        self.tmp.cleanup()

    def _generar(self):
        h, escritos = h_prueba(self.carpeta)
        h["hoy"] = "2026-12-22"
        h["plantilla"] = NOINDEX
        base = h["pagina_suelta"]

        def con_pl(pl, carpeta, nombre, frag):
            base(pl, carpeta, nombre, frag)
            ruta = carpeta / nombre
            ruta.write_text(pl + "\n" + ruta.read_text(encoding="utf-8"), encoding="utf-8")

        h["pagina_suelta"] = con_pl
        salidas = em.generar_paginas(h, self.estado)
        em.canales(h, self.estado)
        return salidas, escritos

    def test_solo_estado_y_universidad_convocatoria_oferta_tienen_ficha(self):
        salidas, _ = self._generar()
        urls = {s["url"]: s for s in salidas}
        self.assertIn(SITIO + "empleo/BOE-A-2026-26508.html", urls)
        self.assertIn(SITIO + "empleo/BOE-A-2026-26852.html", urls)
        self.assertTrue(urls[SITIO + "empleo/BOE-A-2026-26508.html"]["indexable"])
        self.assertTrue(urls[SITIO + "empleo/BOE-A-2026-26852.html"]["indexable"])
        self.assertNotIn(SITIO + "empleo/BOE-A-2026-26853.html", urls)
        self.assertNotIn(SITIO + "empleo/BOE-A-2026-26900.html", urls)
        self.assertNotIn(SITIO + "empleo/BOE-A-2026-26901.html", urls)

    def test_estructura_ficha_y_cero_calculo_fechas(self):
        self._generar()
        html = (self.carpeta / "BOE-A-2026-26508.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="index, follow">', html)
        self.assertNotIn("noindex", html)
        self.assertIn('MIGA=<a href="../">Portada</a> › <a href="./">Empleo público</a> › '
                      '<span aria-current="page">Convocatoria</span>', html)
        self.assertIn("<dt>Organismo</dt><dd>Ministerio del Interior</dd>", html)
        # PR-E3: junto al subgrupo verificado, enlace a la guía oficial de sueldos.
        self.assertIn('<dt>Subgrupo</dt><dd>A2 <span class="em-ficha-sueldo">'
                      '(<a href="sueldos-funcionarios.html#grupo-a2">Sueldo oficial A2 →</a>)</span></dd>', html)
        self.assertIn("Convocatoria del Ministerio del Interior", html)
        self.assertIn("KICKER=Empleo público · Convocatoria estatal", html)
        self.assertIn("<dt>Plazas</dt><dd>126</dd>", html)
        self.assertIn("<dt>Sistema</dt><dd>Oposición</dd>", html)
        self.assertIn("<dt>Plazo de solicitud</dt>", html)
        self.assertIn("<dt>Referencia</dt><dd>BOE-A-2026-26508</dd>", html)
        self.assertIn("https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-26508", html)
        self.assertIn('"@type": "WebPage"', html)
        self.assertIn('"@type": "BreadcrumbList"', html)
        self.assertNotIn("JobPosting", html)
        tit = next(l for l in html.splitlines() if l.startswith("TITLE="))
        desc = next(l for l in html.splitlines() if l.startswith("META_DESC="))
        self.assertNotIn("…", tit)
        self.assertNotIn("…", desc)
        self.assertNotRegex(html.lower(), r"cierra el|fin de plazo|hasta el \d|quedan \d")

    def test_enlaces_internos_en_hub_provincia_y_rss(self):
        _, escritos = self._generar()
        hub = (self.carpeta / "index.html").read_text(encoding="utf-8")
        prov = (self.carpeta / "provincia-madrid.html").read_text(encoding="utf-8")
        rss = escritos["index.xml"]
        self.assertIn('href="BOE-A-2026-26508.html"', hub)
        self.assertIn('href="BOE-A-2026-26508.html"', prov)
        self.assertIn(SITIO + "empleo/BOE-A-2026-26508.html", rss)
        self.assertIn("https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-26900", hub)
        self.assertIn("https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-26900", prov)
        self.assertIn("https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-26900", rss)

    def test_sitemap_empleo_sin_duplicados(self):
        salidas, _ = self._generar()
        entradas = [{"url": s["url"], "lastmod": s["lastmod"]} for s in salidas if s["indexable"]]
        entradas.append({"url": SITIO, "lastmod": "2026-12-22"})
        ficheros = sm.generar(entradas, SITIO)
        self.assertIn("sitemap-empleo.xml", ficheros)
        emp_xml = ficheros["sitemap-empleo.xml"]
        self.assertIn(SITIO + "empleo/", emp_xml)
        self.assertIn(SITIO + "empleo/BOE-A-2026-26508.html", emp_xml)
        self.assertIn(SITIO + "empleo/BOE-A-2026-26852.html", emp_xml)
        self.assertIn(SITIO + "empleo/provincia-madrid.html", emp_xml)
        prioritario = ficheros.get("sitemap-prioritario.xml", "")
        for ruta in ("empleo/policia-nacional/", "empleo/guardia-civil/", "empleo/agentes-hacienda-publica/"):
            self.assertIn(SITIO + ruta, prioritario)
        resto = prioritario
        for ruta in ("empleo/policia-nacional/", "empleo/guardia-civil/", "empleo/agentes-hacienda-publica/"):
            resto = resto.replace(ruta, "")
        self.assertNotIn("empleo/", resto)
        self.assertNotIn("empleo/", ficheros.get("sitemap-otros.xml", ""))
        ix = ET.fromstring(ficheros["sitemap.xml"])
        locs = {s.find(NS + "loc").text for s in ix.iter(NS + "sitemap")}
        self.assertIn(SITIO + "sitemap-empleo.xml", locs)


if __name__ == "__main__":
    unittest.main()
