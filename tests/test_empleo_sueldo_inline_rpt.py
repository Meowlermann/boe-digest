"""PR-E5: sueldo oficial inline en fichas estatales (Hacienda 2026 + RPT AGE + IV Convenio Único),
enlace a sueldos en hubs desde directorio limpio y relectura leido 4 -> 5. Sin red."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from decimal import Decimal
from types import SimpleNamespace

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

import empleo as em  # noqa: E402
import empleo_grupos as eg  # noqa: E402
import empleo_rpt as er  # noqa: E402
import empleo_sueldos as es  # noqa: E402
from test_empleo import h_prueba  # noqa: E402


def _reg(ident, dept, titulo, **kw):
    return {
        "id": ident,
        "fecha": kw.pop("fecha", "2026-12-22"),
        "tipo": kw.pop("tipo", "convocatoria"),
        "dept": dept,
        "epi": kw.pop("epi", ""),
        "titulo": titulo,
        "prov": kw.pop("prov", []),
        "leido": kw.pop("leido", em.LECTURA_ESTADO),
        **kw,
    }


def _estado(regs):
    return {
        "version": 1,
        "dias": {"2026-12-22": {"incluidos": len(regs)}},
        "registros": {r["id"]: {k: v for k, v in r.items() if k != "id"} for r in regs},
    }


# Cifras verificadas en /workspace/estrategia-empleo/fuentes/rpt-pf-datosgob.csv (vigencia 01-10-2026)
# y tablas de Hacienda 2026 (empleo_sueldos.py).
ESPERADO_RPT = {
    "0011-01": ("A1", 26, 645, "47679.04", "48037.02"),
    "0014-01": ("A2", 20, 2088, "31184.10", "34046.12"),
    "0001-01": ("A1", 26, 68, "40632.98", "40632.98"),
    "0902-02": ("A1", 24, 704, "38507.78", "49931.22"),
    "0913-01": ("A2", 20, 352, "35417.98", "44797.42"),
    "0921-01": ("C1", 16, 13414, "22464.56", "40840.82"),
    "0903-01": ("A1", 24, 28, "34022.60", "34287.76"),
    "1502-01": ("A1", 26, 308, "45886.34", "46626.66"),
    "0012-01": ("A1", 26, 9, "47679.04", "47679.04"),
}


class TestDatosRPT(unittest.TestCase):
    def test_integridad_json_rpt(self):
        self.assertEqual(er.comprobar_rpt(), [])
        meta = er.datos_rpt()
        self.assertEqual(meta["vigencia"], "01-10-2026")
        self.assertEqual(len(meta["cuerpos"]), 9)

    def test_nueve_cuerpos_exclusivos_exactos(self):
        titulos = {
            "0011-01": ("MINISTERIO DE HACIENDA", "ingreso en el Cuerpo Superior de Inspectores de Hacienda del Estado."),
            "0014-01": ("MINISTERIO DE HACIENDA", "ingreso en el Cuerpo Técnico de Hacienda."),
            "0001-01": ("MINISTERIO DE ASUNTOS EXTERIORES", "ingreso en la Carrera Diplomática."),
            "0902-02": ("MINISTERIO DEL INTERIOR", "acceso al Cuerpo Superior de Técnicos de Instituciones Penitenciarias."),
            "0913-01": ("MINISTERIO DEL INTERIOR", "ingreso en el Cuerpo Especial de Instituciones Penitenciarias."),
            "0921-01": ("MINISTERIO DEL INTERIOR", "ingreso en el Cuerpo de Ayudantes de Instituciones Penitenciarias."),
            "0903-01": ("MINISTERIO DE LA PRESIDENCIA, JUSTICIA Y RELACIONES CON LAS CORTES",
                        "ingreso en el Cuerpo de Abogados del Estado."),
            "1502-01": ("MINISTERIO DE TRABAJO Y ECONOMÍA SOCIAL",
                        "ingreso en el Cuerpo Superior de Inspectores de Trabajo y Seguridad Social."),
            "0012-01": ("MINISTERIO DE HACIENDA", "ingreso en el Cuerpo Superior de Interventores y Auditores del Estado."),
        }
        for cod, (subg, niv, n_puestos, tmin, tmax) in ESPERADO_RPT.items():
            dept, cola = titulos[cod]
            r = _reg(f"BOE-A-2026-9{cod[:4]}", dept, f"Resolución por la que se convoca proceso selectivo para {cola}")
            with self.subTest(cod):
                res = er.resumen_rpt(r)
                self.assertIsNotNone(res)
                self.assertEqual(res["codigo"], cod)
                self.assertEqual(res["subgrupo"], subg)
                self.assertEqual(res["nivel_min"], niv)
                self.assertEqual(res["puestos_nivel_min"], n_puestos)
                self.assertEqual(res["total_min"], Decimal(tmin))
                self.assertEqual(res["total_max"], Decimal(tmax))
                if cod == "0001-01":
                    self.assertTrue(res["solo_espana"])
                    self.assertEqual(res["puestos_ambito"], 72)
                    self.assertEqual(res["puestos_total"], 505)

    def test_nunca_especifico_en_generales_fuerzas_o_no_estatales(self):
        casos = [
            # Cuerpos generales (EX11 / abiertos)
            ("MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL Y DE LA FUNCIÓN PÚBLICA",
             "proceso selectivo para ingreso en el Cuerpo General Administrativo de la Administración del Estado."),
            ("MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL Y DE LA FUNCIÓN PÚBLICA",
             "proceso selectivo para ingreso en el Cuerpo de Gestión de la Administración Civil del Estado."),
            ("MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL Y DE LA FUNCIÓN PÚBLICA",
             "proceso selectivo para ingreso en el Cuerpo General Auxiliar de la Administración del Estado."),
            ("MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL Y DE LA FUNCIÓN PÚBLICA",
             "proceso selectivo para ingreso en Cuerpos de la Administración General del Estado (Subgrupos A1 y A2)."),
            # Policía Nacional, Guardia Civil y Fuerzas Armadas
            ("MINISTERIO DEL INTERIOR",
             "oposición libre para ingreso en la Escala Básica de la Policía Nacional."),
            ("MINISTERIO DEL INTERIOR",
             "pruebas selectivas para el ingreso directo en la Escala de Cabos y Guardias de la Guardia Civil."),
            ("MINISTERIO DE DEFENSA",
             "proceso de selección para el ingreso en los centros docentes militares de formación de las Fuerzas Armadas."),
            # Estatutarios, autonómicas, universidades, local
            ("MINISTERIO DE SANIDAD",
             "proceso selectivo para acceso a la condición de personal estatutario fijo del Grupo A, Subgrupo A1."),
            ("COMUNIDAD AUTÓNOMA DE CATALUÑA",
             "proceso selectivo para ingreso en el Cuerpo Superior de Inspectores de Hacienda del Estado."),
            ("UNIVERSIDADES",
             "concurso de acceso a plazas del Subgrupo A1 en la Universidad de Oviedo."),
            ("ADMINISTRACIÓN LOCAL",
             "proceso selectivo para cubrir plazas de Auxiliar Administrativo."),
            # Dos cuerpos exclusivos a la vez (ambiguo)
            ("MINISTERIO DE HACIENDA",
             "proceso selectivo en el Cuerpo Superior de Inspectores de Hacienda del Estado y Cuerpo Técnico de Hacienda."),
            # Contradicción de grupo
            ("MINISTERIO DEL INTERIOR",
             "proceso selectivo, Subgrupo A1, en el Cuerpo Especial de Instituciones Penitenciarias."),
        ]
        for i, (dept, titulo) in enumerate(casos):
            r = _reg(f"BOE-A-2026-80{i:03d}", dept, "Resolución por la que se convoca " + titulo)
            with self.subTest(titulo[:50]):
                self.assertIsNone(er.resumen_rpt(r))


class TestConvenioUnico(unittest.TestCase):
    def test_detecta_iv_convenio_con_grupos_verificables(self):
        r = _reg(
            "BOE-A-2026-26428",
            "MINISTERIO DE DEFENSA",
            "Resolución 430/38486/2026, de 4 de diciembre, de la Subsecretaría, por la que se convoca "
            "proceso selectivo para ingreso, por el sistema general de acceso libre, como personal laboral fijo "
            "en los grupos profesionales M1, E2 y E1, sujetos al IV Convenio colectivo único para el personal "
            "laboral de la Administración General del Estado.",
        )
        self.assertEqual(er.convenio_unico_grupos(r), ["M1", "E2", "E1"])
        html = er.bloque_sueldo_ficha(r, str, str)
        self.assertIn("IV Convenio Único", html)
        self.assertIn("22.274,14", html)
        self.assertIn("19.269,04", html)
        self.assertIn("18.738,44", html)
        self.assertIn("Faltan los complementos de cada puesto", html)

    def test_no_detecta_v_convenio_ni_fuera_ni_sin_grupos(self):
        casos = [
            # AEAT V Convenio (T3, T5, I1)
            ("MINISTERIO DE HACIENDA",
             "acceso libre a los grupos profesionales T3 y T5 sujetos al V Convenio Colectivo de personal laboral de la AEAT."),
            # Fuera de convenio
            ("MINISTERIO DE CULTURA",
             "ingreso como personal laboral fijo, fuera de convenio."),
            # Menciona IV Convenio Único (anexo II) pero sin grupo profesional M3-E1
            ("MINISTERIO DE CULTURA",
             "Escala Auxiliar de Archivos, Bibliotecas y Museos y cambio de régimen jurídico del personal laboral "
             "incluido en el anexo II del IV Convenio Único para el personal laboral de la AGE."),
            # Autonómica
            ("COMUNIDAD AUTÓNOMA DE ANDALUCÍA",
             "personal laboral fijo en el grupo profesional M1 del IV Convenio Único."),
        ]
        for i, (dept, tit) in enumerate(casos):
            r = _reg(f"BOE-A-2026-81{i:03d}", dept, tit)
            with self.subTest(tit[:45]):
                self.assertEqual(er.convenio_unico_grupos(r), [])


class TestRenderFichasYHubsLimpios(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.carpeta = pathlib.Path(self.tmp.name) / "empleo"
        h, _ = h_prueba(self.carpeta)
        h["hoy"] = "2026-12-22"
        self.regs = [
            # 1. Cuerpo exclusivo RPT: Inspectores de Hacienda (A1)
            _reg("BOE-A-2026-26951", "MINISTERIO DE HACIENDA",
                 "Resolución por la que se convoca proceso selectivo para ingreso en el "
                 "Cuerpo Superior de Inspectores de Hacienda del Estado."),
            # 2. Carrera Diplomática (A1, solo España)
            _reg("BOE-A-2026-26804", "MINISTERIO DE ASUNTOS EXTERIORES",
                 "Resolución por la que se convoca proceso selectivo para ingreso en la Carrera Diplomática."),
            # 3. Cuerpo general estatal (C1): base + destino SÍ, RPT NO
            _reg("BOE-A-2026-26950", "MINISTERIO DE HACIENDA",
                 "Resolución por la que se convoca proceso selectivo para ingreso en el "
                 "Cuerpo General Administrativo de la Administración del Estado."),
            # 4. Policía Nacional: sin RPT
            _reg("BOE-A-2026-26999", "MINISTERIO DEL INTERIOR",
                 "Resolución por la que se convoca oposición libre para ingreso en la Policía Nacional."),
            # 5. IV Convenio Único: M1, E2, E1
            _reg("BOE-A-2026-26428", "MINISTERIO DE DEFENSA",
                 "Resolución por la que se convoca proceso selectivo como personal laboral fijo en los "
                 "grupos profesionales M1, E2 y E1, sujetos al IV Convenio colectivo único para el personal "
                 "laboral de la Administración General del Estado."),
            # 6. Universidad con A1: sin bloque estatal
            _reg("BOE-A-2026-26852", "UNIVERSIDADES",
                 "Resolución de la Universidad de Oviedo por la que se convoca acceso al Subgrupo A1.",
                 campos={"cuerpo": "Escala Técnica", "grupo": "A1"}),
        ]
        self.salidas = em.generar_paginas(h, _estado(self.regs))

    def tearDown(self):
        self.tmp.cleanup()

    def _leer(self, nombre):
        return (self.carpeta / nombre).read_text(encoding="utf-8")

    def test_ficha_cuerpo_exclusivo_con_rpt(self):
        html = self._leer("BOE-A-2026-26951.html")
        self.assertIn('class="em-ficha-sueldo-bloque"', html)
        self.assertIn("28.566,94", html)
        self.assertIn("35.323,76", html)
        self.assertIn('href="sueldos-funcionarios.html#grupo-a1"', html)
        self.assertIn("47.679,04", html)
        self.assertIn("48.037,02", html)
        self.assertIn("01-10-2026", html)
        self.assertIn("puestos de nivel más bajo reservados a este cuerpo", html)
        self.assertNotIn("lo que cobrarás al entrar", html.lower())
        self.assertNotIn("104.362,52", html)
        self.assertNotIn("boletín", html.lower().replace("boletín oficial del estado", ""))

    def test_ficha_carrera_diplomatica_solo_espana(self):
        html = self._leer("BOE-A-2026-26804.html")
        self.assertIn("40.632,98", html)
        self.assertIn("en España", html)
        self.assertIn("72 puestos en España", html)
        self.assertIn("indemnización por residencia", html)

    def test_ficha_cuerpo_general_solo_hacienda_sin_rpt(self):
        html = self._leer("BOE-A-2026-26950.html")
        self.assertIn('class="em-ficha-sueldo-bloque"', html)
        self.assertIn("18.492,62", html)
        self.assertIn("21.292,62", html)
        self.assertIn('href="sueldos-funcionarios.html#grupo-c1"', html)
        self.assertIn("Falta el complemento específico de cada puesto", html)
        self.assertNotIn("RPT AGE", html)

    def test_ficha_policia_sin_rpt_ni_estimacion(self):
        html = self._leer("BOE-A-2026-26999.html")
        self.assertNotIn('class="em-ficha-sueldo-bloque"', html)
        self.assertNotIn("RPT AGE", html)

    def test_ficha_iv_convenio_unico(self):
        html = self._leer("BOE-A-2026-26428.html")
        self.assertIn('class="em-ficha-sueldo-bloque"', html)
        self.assertIn("22.274,14", html)
        self.assertIn("19.269,04", html)
        self.assertIn("18.738,44", html)
        self.assertIn("Faltan los complementos de cada puesto", html)
        self.assertNotIn("RPT AGE", html)

    def test_nueve_hubs_enlazan_sueldos_desde_directorio_limpio(self):
        # Directorio temporal completamente limpio: los 9 hubs deben enlazar a sueldos-funcionarios.html
        # y los 4 hubs de grupo deben conservar la palabra «brutos».
        for g in ("A1", "A2", "C1", "C2"):
            html = self._leer(eg.archivo_grupo(g))
            self.assertIn(f'href="sueldos-funcionarios.html#grupo-{g.lower()}"', html, g)
            self.assertIn("brutos", html, g)
        for a in eg.AMBITOS:
            html = self._leer(eg.archivo_ambito(a["slug"]))
            self.assertIn('href="sueldos-funcionarios.html"', html, a["slug"])


class TestRelecturaFichasAntiguas(unittest.TestCase):
    def test_releer_pendientes_actualiza_leido_4_a_5_e_idempotente(self):
        with tempfile.TemporaryDirectory() as td:
            ruta = pathlib.Path(td) / "empleo.json"
            est = {
                "version": 1,
                "dias": {"2026-12-22": {"incluidos": 3}},
                "registros": {
                    "BOE-A-2026-26508": {
                        "fecha": "2026-12-18", "tipo": "convocatoria",
                        "dept": "MINISTERIO DEL INTERIOR",
                        "titulo": "Resolución por la que se convoca proceso selectivo en el Cuerpo Especial de Instituciones Penitenciarias.",
                        "prov": [], "leido": 4,
                    },
                    "BOE-A-2026-26852": {
                        "fecha": "2026-12-22", "tipo": "convocatoria",
                        "dept": "UNIVERSIDADES",
                        "titulo": "Resolución de la Universidad de Oviedo por la que se convoca concurso de acceso a plazas.",
                        "prov": [], "leido": 4,
                    },
                    "BOE-A-2026-26900": {
                        "fecha": "2026-12-22", "tipo": "convocatoria",
                        "dept": "MINISTERIO DE HACIENDA",
                        "titulo": "Resolución ya al día.",
                        "prov": [], "leido": em.LECTURA_ESTADO,
                    },
                },
            }
            em.guardar(est, ruta)
            pedidas = []

            def fake_get(url):
                pedidas.append(url)
                return SimpleNamespace(
                    text="<html><body><p>Se convocan 126 plazas del Subgrupo A2 por el sistema de oposición. "
                         "El plazo de presentación de solicitudes será de veinte días hábiles.</p></body></html>"
                )

            # 1. Solo estado: relee 26508 (leido 4 -> 5), no toca 26852 (univ) ni 26900 (ya 5)
            c1 = em.releer_pendientes(get=fake_get, log=lambda *_: None, ruta=ruta,
                                      familias=("estado",), pausa=0, hoy="2026-12-22")
            self.assertEqual(c1, {"pendientes": 1, "leidas": 1, "fallos": 0, "restantes": 0})
            self.assertEqual(len(pedidas), 1)
            self.assertIn("BOE-A-2026-26508", pedidas[0])
            guardado = json.loads(ruta.read_text(encoding="utf-8"))
            self.assertEqual(guardado["registros"]["BOE-A-2026-26508"]["leido"], em.LECTURA_ESTADO)
            self.assertEqual(guardado["registros"]["BOE-A-2026-26852"]["leido"], 4)

            # 2. Idempotente: repetir solo estado no hace peticiones
            c2 = em.releer_pendientes(get=fake_get, log=lambda *_: None, ruta=ruta,
                                      familias=("estado",), pausa=0, hoy="2026-12-22")
            self.assertEqual(c2, {"pendientes": 0, "leidas": 0, "fallos": 0, "restantes": 0})
            self.assertEqual(len(pedidas), 1)

            # 3. Todas las familias: ahora relee 26852
            c3 = em.releer_pendientes(get=fake_get, log=lambda *_: None, ruta=ruta,
                                      familias=em.FAMILIAS_FICHA, pausa=0, hoy="2026-12-22")
            self.assertEqual(c3, {"pendientes": 1, "leidas": 1, "fallos": 0, "restantes": 0})
            self.assertEqual(len(pedidas), 2)
            self.assertIn("BOE-A-2026-26852", pedidas[1])


if __name__ == "__main__":
    unittest.main()
