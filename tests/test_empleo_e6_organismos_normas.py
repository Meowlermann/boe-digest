"""PR-E6: fichas /empleo/<organismo>.html en lista ligera (fila_lista), sin
tarjetas, y bloque discreto hacia /empleo/ en las fichas /normas/ de materia
laboral o que citan el EBEP. Sin red."""
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import build  # noqa: E402
import empleo as em  # noqa: E402
from test_empleo import TestPaginas, h_prueba  # noqa: E402

NO_ORGANISMO = {"index.html", "provincias.html", "organismos.html", "sueldos-funcionarios.html"}
FILA = r'<li class="em-fila[^"]*".*?</li>'


def organismos(carpeta: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in carpeta.glob("*.html")
                  if p.name not in NO_ORGANISMO
                  and not p.name.startswith(("provincia-", "BOE-A-", "grupo-", "ambito-")))


class OrganismosEnFilas(unittest.TestCase):
    setUp = TestPaginas.setUp
    tearDown = TestPaginas.tearDown
    def generar(self):
        h, _ = h_prueba(self.carpeta)
        em.generar_paginas(h, self.estado)
        return organismos(self.carpeta)

    def test_todas_las_fichas_de_organismo_sin_tarjetas(self):
        orgs = self.generar()
        self.assertTrue(orgs)
        for p in orgs:
            h = p.read_text(encoding="utf-8")
            with self.subTest(p.name):
                self.assertNotIn("em-card", h)
                self.assertNotIn('class="em-chip"', h)
                self.assertIn('CUERPO=<div class="tr-ix-em-filas tr-ix-em-org">', h)
                self.assertTrue(re.findall(FILA, h, re.S))

    def test_misma_fila_que_las_provincias(self):
        self.generar()
        def titulos(html):
            out = {}
            for li in re.findall(FILA, html, re.S):
                ident = re.search(r"BOE-A-\d{4}-\d+", li).group(0)
                m = re.search(r'<span class="em-f-tit">(.*?)</span>', li)
                if m:
                    out.setdefault(ident, m.group(1))
            return out
        prov = {}
        for p in self.carpeta.glob("provincia-*.html"):
            prov.update(titulos(p.read_text(encoding="utf-8")))
        comunes = 0
        for p in organismos(self.carpeta):
            h = p.read_text(encoding="utf-8")
            for li in re.findall(FILA, h, re.S):
                self.assertEqual(li.count("<a "), 1)
                self.assertNotRegex(li, r"(?i)cierra|abiert[oa] hasta|quedan \d")
            for ident, t in titulos(h).items():
                if ident in prov:
                    comunes += 1
                    self.assertEqual(t, prov[ident], ident)
        self.assertTrue(comunes)

    def test_sin_tarjetas_en_todo_empleo(self):
        self.generar()
        for p in self.carpeta.glob("*.html"):
            self.assertNotIn("em-card", p.read_text(encoding="utf-8"), p.name)

    def test_determinista(self):
        a = [p.read_text(encoding="utf-8") for p in self.generar()]
        b = [p.read_text(encoding="utf-8") for p in self.generar()]
        self.assertEqual(a, b)


class EnlacesDesdeNormas(unittest.TestCase):
    def test_materia_laboral(self):
        s = {"ref": "BOE-A-2026-1", "titulo_oficial": "Real Decreto 1/2026 sobre el salario mínimo.",
             "headline": "SUBE EL SALARIO"}
        self.assertIn("laboral", build.materias_de(build.titulo_oficial_de(s), s["headline"]))
        b = build.bloque_empleo_norma(s)
        self.assertIn('href="/empleo/"', b)
        self.assertIn('href="/empleo/sueldos-funcionarios.html"', b)
        self.assertIn('class="norma-empleo"', b)

    def test_cita_ebep_variantes(self):
        for texto in (
            "de acuerdo con el EBEP",
            "el artículo 36.3 del TREBEP",
            "el texto refundido de la Ley del Estatuto Básico del Empleado Público",
            "el TEXTO REFUNDIDO DE LA LEY DEL ESTATUTO BASICO DEL EMPLEADO PUBLICO",
            "aprobado por el Real Decreto Legislativo 5/2015, de 30 de octubre",
        ):
            with self.subTest(texto):
                s = {"ref": "BOE-A-2026-2", "titulo_oficial": "Resolución de archivo.",
                     "headline": "ARCHIVO", "materia": texto}
                self.assertNotIn("laboral", build.materias_de(build.titulo_oficial_de(s), s["headline"]))
                self.assertTrue(build.cita_ebep(s))
                self.assertIn("norma-empleo", build.bloque_empleo_norma(s))

    def test_rdl_42_2026_como_24700(self):
        # BOE-A-2026-24700: el título oficial nombra el Estatuto Básico del
        # Empleado Público y el Real Decreto Legislativo 5/2015.
        s = {"ref": "BOE-A-2026-24700",
             "titulo_oficial": ("Real Decreto-ley 42/2026, de 24 de noviembre, por el que se modifican el "
                                "texto refundido de la Ley del Estatuto de los Trabajadores, aprobado por el "
                                "Real Decreto Legislativo 2/2015, de 23 de octubre, y el texto refundido de "
                                "la Ley del Estatuto Básico del Empleado Público, aprobado por el Real "
                                "Decreto Legislativo 5/2015, de 30 de octubre, en materia de adaptación y "
                                "reducción de jornada."),
             "headline": "CAMBIA EL TEXTO REFUNDIDO DE LA LEY DEL ESTATUTO DE LOS TRABAJADORES"}
        self.assertTrue(build.norma_enlaza_empleo(s))
        self.assertIn("/empleo/sueldos-funcionarios.html", build.bloque_empleo_norma(s))

    def test_norma_ajena_sin_bloque(self):
        for s in (
            {"ref": "BOE-A-2026-3", "titulo_oficial": "Real Decreto 925/2015, de 16 de octubre, del estatuto.",
             "headline": "ESTATUTO", "materia": "Conforme a la Ley 5/2015 y al Real Decreto 1085/2015."},
            {"ref": "BOE-A-2026-4", "titulo_oficial": "Orden por la que se regula la pesca de cerco.",
             "headline": "VEDA", "body": ["Un empleado público notificó el acuerdo."]},
            {"ref": "BOE-A-2026-5", "titulo_oficial": "Resolución sobre el impuesto.", "headline": "IVA"},
        ):
            with self.subTest(s["ref"]):
                self.assertFalse(build.norma_enlaza_empleo(s))
                self.assertEqual(build.bloque_empleo_norma(s), "")

    def test_no_depende_de_que_exista_el_fichero(self):
        s = {"ref": "BOE-A-2026-6", "titulo_oficial": "Convenio colectivo estatal.", "headline": "CONVENIO"}
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(build, "EMPLEO_DIR", pathlib.Path(tmp) / "empleo"), \
                 mock.patch.object(pathlib.Path, "exists", return_value=False):
                b = build.bloque_empleo_norma(s)
        self.assertIn('href="/empleo/sueldos-funcionarios.html"', b)
        self.assertIn('href="/empleo/"', b)

    def test_bloque_discreto_sin_subrayado(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        reglas = [l for l in css.splitlines() if "norma-empleo" in l]
        self.assertTrue(reglas)
        for l in reglas:
            self.assertNotIn("underline", l)
            self.assertNotIn("gradient", l)
            self.assertNotIn("box-shadow", l)
        self.assertIn('"CUERPO": cuerpo_boe_ssr(s, day) + bloque_empleo_norma(s)',
                      (RAIZ / "build.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
