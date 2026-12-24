"""PR-E4: hubs por grupo (A1–C2) y grandes ámbitos de empleo público."""

import datetime as dt
import json
import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import empleo as em  # noqa: E402
import empleo_campos as ec  # noqa: E402
import empleo_grupos as eg  # noqa: E402
import empleo_sueldos as es  # noqa: E402
import sitemap  # noqa: E402

SITE = "https://terceracamara.es/"


def reg(ident, dept, titulo, tipo="convocatoria", fecha="2026-12-01", **kw):
    return {"id": ident, "dept": dept, "epi": kw.pop("epi", ""), "titulo": titulo, "tipo": tipo,
            "fecha": fecha, "prov": [], **kw}


def estado(regs):
    return {"version": 1, "dias": {}, "registros": {r["id"]: {k: v for k, v in r.items() if k != "id"} for r in regs}}


class ClasificacionGrupos(unittest.TestCase):
    def test_grupo_dicho_en_el_titulo(self):
        r = reg("BOE-A-2026-21843", "UNIVERSIDADES",
                "Resolución de 13 de octubre de 2026, de la Universitat Politècnica de València, por la que se "
                "convocan pruebas selectivas de acceso, por el sistema general de acceso libre, al Subgrupo A1.")
        self.assertEqual(eg.grupos_de(r), ["A1"])

    def test_subgrupos_en_plural(self):
        r = reg("BOE-A-2026-24676", "UNIVERSIDADES",
                "Resolución de 18 de noviembre de 2026, de la Universidad Complutense de Madrid, por la que se "
                "publica la convocatoria de procesos selectivos de acceso, por el sistema general de acceso libre, "
                "a Escalas de los Subgrupos A2, C1 y C2.")
        self.assertEqual(eg.grupos_de(r), ["A2", "C1", "C2"])

    def test_cuerpos_estatales_comprobados(self):
        casos = [
            ("MINISTERIO DE HACIENDA", "en el Cuerpo Superior de Inspectores de Hacienda del Estado.", ["A1"]),
            ("MINISTERIO DEL INTERIOR", "en el Cuerpo Especial de Instituciones Penitenciarias.", ["A2"]),
            ("MINISTERIO DEL INTERIOR", "en el Cuerpo de Enfermeros de Instituciones Penitenciarias.", ["A2"]),
            ("MINISTERIO DE HACIENDA", "en el Cuerpo General Administrativo de la Administración del Estado, "
                                      "especialidad de Agentes de la Hacienda Pública.", ["C1"]),
            ("MINISTERIO DE DEFENSA", "en el Cuerpo de Oficiales de Arsenales de la Armada.", ["C2"]),
            ("MINISTERIO DE DEFENSA", "al Cuerpo de Ingenieros Técnicos de Arsenales de la Armada.", ["A2"]),
        ]
        for i, (dept, cola, esperado) in enumerate(casos):
            r = reg(f"BOE-A-2026-{30000 + i}", dept,
                    "Resolución de 1 de diciembre de 2026, de la Subsecretaría, por la que se convoca proceso "
                    "selectivo para ingreso, por el sistema general de acceso libre, " + cola)
            self.assertEqual(eg.grupos_de(r), esperado, cola)

    def test_no_se_deduce_de_nombres_parecidos(self):
        # Casos frontera: nombres que «parecen» de un grupo pero no están comprobados,
        # personal laboral, cuerpos de varios grupos y escalas universitarias.
        casos = [
            ("UNIVERSIDADES", "en la Escala de Auxiliares de Archivos, Bibliotecas y Museos."),
            ("UNIVERSIDADES", "en la Escala Auxiliar de Conservación y Mantenimiento."),
            ("UNIVERSIDADES", "en la Escala de Gestión."),
            ("UNIVERSIDADES", "a plazas de cuerpos docentes universitarios."),
            ("MINISTERIO DE HACIENDA", "para la provisión de plaza de personal laboral fijo, Ingeniero/a Técnico/a Industrial."),
            ("MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL Y DE LA FUNCIÓN PÚBLICA",
             "para el ingreso y el acceso en Cuerpos de la Administración General del Estado."),
            ("MINISTERIO DE DEFENSA", "como personal laboral fijo en los grupos profesionales M1, E2 y E1."),
            ("ADMINISTRACIÓN LOCAL", "para proveer una plaza de Auxiliar Administrativo."),
        ]
        for i, (dept, cola) in enumerate(casos):
            r = reg(f"BOE-A-2026-{31000 + i}", dept,
                    "Resolución de 1 de diciembre de 2026, por la que se convoca proceso selectivo " + cola)
            self.assertEqual(eg.grupos_de(r), [], cola)

    def test_cuerpo_estatal_no_se_aplica_a_autonomicas(self):
        r = reg("BOE-A-2026-32000", "COMUNIDAD AUTÓNOMA DE CATALUÑA",
                "Resolución de 1 de diciembre de 2026, por la que se convoca proceso selectivo para ingreso en el "
                "Cuerpo de Oficiales de Arsenales.")
        self.assertEqual(eg.grupos_de(r), [])

    def test_contradiccion_titulo_cuerpo_no_clasifica(self):
        r = reg("BOE-A-2026-32001", "MINISTERIO DEL INTERIOR",
                "Resolución de 1 de diciembre de 2026, por la que se convoca proceso selectivo para ingreso, "
                "Subgrupo A1, en el Cuerpo Especial de Instituciones Penitenciarias.")
        self.assertEqual(eg.grupos_de(r), [])


class ClasificacionAmbitos(unittest.TestCase):
    def test_ambitos(self):
        casos = [
            ("CONSEJO GENERAL DEL PODER JUDICIAL", "Carrera Judicial",
             "Acuerdo de 1 de diciembre de 2026, por el que se convoca concurso para la provisión de cargos judiciales.",
             ["justicia"]),
            ("MINISTERIO DE LA PRESIDENCIA, JUSTICIA Y RELACIONES CON LAS CORTES", "Notarías",
             "Resolución por la que se convoca concurso para la provisión de notarías vacantes.", ["justicia"]),
            ("MINISTERIO DE LA PRESIDENCIA, JUSTICIA Y RELACIONES CON LAS CORTES", "Personal laboral",
             "Resolución por la que se convoca proceso selectivo de plazas de Oficial/Oficiala Tercera.", []),
            ("MINISTERIO DE HACIENDA", "Personal laboral", "Resolución por la que se convoca plaza de personal laboral fijo.",
             ["hacienda"]),
            ("MINISTERIO DE SANIDAD", "Personal estatutario", "Resolución por la que se convoca proceso selectivo.", ["sanidad"]),
            ("MINISTERIO DE DEFENSA", "Personal estatutario de los servicios de salud",
             "Resolución por la que se convoca proceso selectivo de personal estatutario fijo.", ["seguridad-defensa"]),
            ("MINISTERIO DEL INTERIOR", "Cuerpo Especial de Instituciones Penitenciarias",
             "Resolución por la que se convoca proceso selectivo.", ["seguridad-defensa"]),
            ("UNIVERSIDADES", "Escala de Gestión", "Resolución por la que se convoca proceso selectivo.", ["universidades"]),
            ("COMUNIDAD AUTÓNOMA DE CATALUÑA", "Notarías",
             "Resolución por la que se convoca concurso para la provisión de notarías vacantes.", []),
            ("ADMINISTRACIÓN LOCAL", "x", "Resolución por la que se convoca una plaza.", []),
        ]
        for i, (dept, epi, tit, esperado) in enumerate(casos):
            r = reg(f"BOE-A-2026-{33000 + i}", dept, tit, epi=epi)
            self.assertEqual(eg.ambitos_de(r), esperado, tit)

    def test_base_excluye_anulaciones_listas_y_anuncios(self):
        regs = [
            reg("BOE-A-2026-1", "MINISTERIO DE HACIENDA", "Resolución por la que se convoca proceso selectivo."),
            reg("BOE-A-2026-2", "MINISTERIO DE HACIENDA",
                "Resolución por la que se deja sin efecto la convocatoria del proceso selectivo."),
            reg("BOE-A-2026-3", "MINISTERIO DE HACIENDA",
                "Resolución por la que se publica la relación de aspirantes que han aprobado el proceso selectivo."),
            reg("BOE-A-2026-4", "MINISTERIO DE LA PRESIDENCIA, JUSTICIA Y RELACIONES CON LAS CORTES",
                "Resolución por la que se anuncia la fecha, hora y lugar de celebración del primer ejercicio de la "
                "oposición entre notarias y notarios."),
            reg("BOE-A-2026-5", "MINISTERIO DE HACIENDA", "Resolución de traslados.", tipo="provision"),
            reg("BOE-A-2026-6", "ADMINISTRACIÓN LOCAL", "Resolución por la que se convoca una plaza."),
        ]
        ids = [r["id"] for r in eg.base(regs, em.tiene_ficha, em.es_convocatoria)]
        self.assertEqual(ids, ["BOE-A-2026-1"])

    def test_grupo_b_solo_con_contenido_real(self):
        b = [reg(f"BOE-A-2026-{i}", "MINISTERIO DE HACIENDA", "x") for i in range(eg.MIN_B)]
        _, _, grupos = eg.reparto([])
        self.assertNotIn("B", grupos)
        self.assertEqual(grupos, ["A1", "A2", "C1", "C2"])


class RenderReal(unittest.TestCase):
    """Sobre el sitio generado por build.py, si existe (como en CI)."""

    def test_robots_index_en_render_real(self):
        carpeta = ROOT / "empleo"
        hubs = sorted(carpeta.glob("grupo-*.html")) + sorted(carpeta.glob("ambito-*.html"))
        if not hubs:
            self.skipTest("sin render")
        for p in hubs:
            html = p.read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="index, follow">', html, p.name)
            self.assertIn('"@type":"WebPage"', html.replace(" ", ""), p.name)
        sm = (ROOT / "sitemap-empleo.xml").read_text(encoding="utf-8")
        for p in hubs:
            self.assertEqual(sm.count(f"/empleo/{p.name}<"), 1, p.name)
        for otro in ("sitemap-prioritario.xml", "sitemap-otros.xml"):
            if (ROOT / otro).exists():
                self.assertNotIn("/empleo/grupo-", (ROOT / otro).read_text(encoding="utf-8"), otro)
                self.assertNotIn("/empleo/ambito-", (ROOT / otro).read_text(encoding="utf-8"), otro)
        idx = carpeta / "index.html"
        self.assertLess(idx.stat().st_size, 75 * 1024)


class Paginas(unittest.TestCase):
    def setUp(self):
        from test_empleo import h_prueba
        self.tmp = tempfile.TemporaryDirectory()
        self.carpeta = pathlib.Path(self.tmp.name) / "empleo"
        self.h, _ = h_prueba(self.carpeta)
        hoy = dt.date.today().isoformat()
        self.regs = [
            reg("BOE-A-2026-40001", "MINISTERIO DE HACIENDA",
                "Resolución de 1 de diciembre de 2026, de la Presidencia de la Agencia Estatal de Administración "
                "Tributaria, por la que se convoca proceso selectivo para ingreso en el Cuerpo Superior de "
                "Inspectores de Hacienda del Estado.", fecha=hoy),
            reg("BOE-A-2026-40002", "MINISTERIO DEL INTERIOR",
                "Resolución de 1 de diciembre de 2026, de la Subsecretaría, por la que se convoca proceso selectivo "
                "para ingreso en el Cuerpo Especial de Instituciones Penitenciarias.", fecha=hoy),
            reg("BOE-A-2026-40003", "UNIVERSIDADES",
                "Resolución de 1 de diciembre de 2026, de la Universidad de Prueba, por la que se convoca proceso "
                "selectivo para ingreso en la Escala Auxiliar.", fecha=hoy),
            reg("BOE-A-2026-40004", "CONSEJO GENERAL DEL PODER JUDICIAL",
                "Acuerdo de 1 de diciembre de 2026, por el que se convoca concurso para la provisión de cargos judiciales.",
                fecha=hoy),
            reg("BOE-A-2026-40005", "MINISTERIO DE HACIENDA",
                "Resolución de 1 de diciembre de 2026, por la que se deja sin efecto la convocatoria en el Cuerpo "
                "General Administrativo de la Administración del Estado.", fecha=hoy),
        ]
        self.salidas = em.generar_paginas(self.h, estado(self.regs))

    def tearDown(self):
        self.tmp.cleanup()

    def leer(self, nombre):
        return (self.carpeta / nombre).read_text(encoding="utf-8")

    def test_hubs_generados_indexables_y_con_datos_estructurados(self):
        urls = {s["url"]: s for s in self.salidas}
        for n in ["grupo-a1.html", "grupo-a2.html", "grupo-c1.html", "grupo-c2.html",
                  "ambito-justicia.html", "ambito-hacienda.html", "ambito-sanidad.html",
                  "ambito-seguridad-defensa.html", "ambito-universidades.html"]:
            self.assertIn(f"{SITE}empleo/{n}", urls, n)
            self.assertTrue(urls[f"{SITE}empleo/{n}"]["indexable"], n)
            html = self.leer(n)
            # La plantilla de prueba no trae <meta robots>: se comprueba sobre el render real.
            self.assertNotIn("noindex", html, n)
            self.assertIn('"@type": "WebPage"', html, n)
            self.assertIn('"@type": "BreadcrumbList"', html, n)
            self.assertIn("Portada</a> › <a href=\"./\">Empleo público</a> › ", html, n)
            self.assertNotIn("JobPosting", html)
        self.assertFalse((self.carpeta / "grupo-b.html").exists())

    def test_listas_ligeras_enlazan_a_fichas_propias_sin_anulaciones(self):
        html = self.leer("grupo-a1.html")
        self.assertIn('<ul class="ix-lista"><li class="em-fila', html)
        self.assertIn('href="BOE-A-2026-40001.html"', html)
        self.assertNotIn("em-card", html)
        a2 = self.leer("grupo-a2.html")
        self.assertIn('href="BOE-A-2026-40002.html"', a2)
        for n in self.carpeta.glob("grupo-*.html"):
            self.assertNotIn("BOE-A-2026-40005", n.read_text(encoding="utf-8"), n.name)
        self.assertNotIn("BOE-A-2026-40005", self.leer("ambito-hacienda.html"))
        self.assertIn('href="BOE-A-2026-40004.html"', self.leer("ambito-justicia.html"))
        self.assertIn('href="BOE-A-2026-40003.html"', self.leer("ambito-universidades.html"))

    def test_resumen_salarial_reutiliza_empleo_sueldos(self):
        for g in ("A1", "A2", "C1", "C2"):
            html = self.leer(eg.archivo_grupo(g))
            r = es.resumen_grupo(g)
            self.assertIn(r["anual_txt"], html, g)
            self.assertIn(r["destino_min_txt"], html, g)
            self.assertIn(r["destino_max_txt"], html, g)
            self.assertIn("no se estiman aquí", html)
        # Sin la guía de PR-E3 en esta versión no se enlaza a una página que no existe.
        self.assertNotIn("sueldos-funcionarios.html", self.leer("grupo-a1.html"))
        (self.carpeta / "sueldos-funcionarios.html").write_text("x", encoding="utf-8")
        em.generar_paginas(self.h, estado(self.regs))
        self.assertIn('href="sueldos-funcionarios.html#grupo-a1"', self.leer("grupo-a1.html"))
        self.assertIn('href="sueldos-funcionarios.html"', self.leer("ambito-sanidad.html"))

    def test_mismo_modulo_que_pr_e3(self):
        self.assertIs(eg.empleo_sueldos, es)

    def test_sitemap_empleo(self):
        for n in ("grupo-a1.html", "grupo-c2.html", "ambito-justicia.html", "ambito-universidades.html"):
            self.assertEqual(sitemap.seccion(f"{SITE}empleo/{n}", "2026-12-01", SITE), "empleo", n)
        self.assertEqual(sitemap.seccion(f"{SITE}empleo/organismos.html", "2026-12-01", SITE), "otros")

    def test_accesos_desde_empleo_y_peso(self):
        idx = self.leer("index.html")
        self.assertIn('id="em-grupos-ambitos"', idx)
        for n in ("grupo-a1.html", "grupo-c2.html", "ambito-justicia.html", "ambito-universidades.html"):
            self.assertIn(f'href="{n}"', idx)
        # Los accesos van después de las provincias y de «las últimas».
        self.assertLess(idx.index('id="t-convocatoria"'), idx.index('id="em-grupos-ambitos"'))

    def test_sin_calculo_de_fechas_ni_boletin(self):
        for n in list(self.carpeta.glob("grupo-*.html")) + list(self.carpeta.glob("ambito-*.html")):
            html = n.read_text(encoding="utf-8")
            cuerpo = html[html.index('class="em-hub"'):]
            self.assertNotRegex(cuerpo, r"(?i)quedan \d+ d[ií]as|d[ií]as restantes|fecha l[ií]mite:", n.name)
            self.assertNotRegex(re.sub(r"(?i)bolet[ií]n(?:es)?\s+oficial(?:es)?", "", cuerpo), r"(?i)bolet[ií]n", n.name)


if __name__ == "__main__":
    unittest.main()
