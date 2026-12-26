"""M1 (informe 76): la cabecera «Datos al…» de las fichas /empleo/<organismo>.html
es la fecha del último BOE recogido en el catálogo de empleo, la misma que
/empleo/ y los hubs, no la del último anuncio propio del organismo. Sin red."""
import pathlib
import re
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import empleo as em  # noqa: E402
import test_empleo as te  # noqa: E402
import test_empleo_e6_organismos_normas as e6  # noqa: E402


def edicion(p: pathlib.Path) -> str:
    m = re.search(r"^EDITION_DATE=(.*)$", p.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


class FechaDatosOrganismo(unittest.TestCase):
    setUp = te.TestPaginas.setUp
    tearDown = te.TestPaginas.tearDown

    def test_cabecera_con_la_fecha_del_catalogo(self):
        h, _ = te.h_prueba(self.carpeta)
        em.generar_paginas(h, self.estado)
        ref = em.fecha_referencia(self.estado, "2026-10-27")
        esperada = f"Datos al {ref}"
        self.assertEqual(edicion(self.carpeta / "index.html"), esperada)
        orgs = e6.organismos(self.carpeta)
        self.assertTrue(orgs)
        antiguas = 0
        for p in orgs:
            with self.subTest(p.name):
                self.assertEqual(edicion(p), esperada)
            cuerpo = p.read_text(encoding="utf-8")
            fechas = re.findall(r'data-fecha="(\d{4}-\d{2}-\d{2})"', cuerpo)
            if fechas and max(fechas) < ref:
                antiguas += 1
        # Hay organismos cuyo último anuncio es anterior al último BOE del catálogo:
        # antes mostraban esa fecha antigua en la cabecera.
        self.assertTrue(antiguas)

    def test_organismo_con_ultimo_anuncio_antiguo(self):
        # Un organismo cuyo último anuncio es del 20-10 y el catálogo llega al 27-10.
        regs = {
            "BOE-A-2026-1": {"fecha": "2026-10-20", "tipo": "convocatoria", "dept": "MINISTERIO VIEJO",
                             "prov": [], "titulo": "Resolución por la que se convoca proceso selectivo"},
            "BOE-A-2026-2": {"fecha": "2026-10-27", "tipo": "convocatoria", "dept": "MINISTERIO NUEVO",
                             "prov": [], "titulo": "Resolución por la que se convoca proceso selectivo"},
        }
        h, _ = te.h_prueba(self.carpeta)
        em.generar_paginas(h, {"version": 1, "registros": regs, "dias": {}})
        viejo = self.carpeta / "ministerio-viejo.html"
        self.assertTrue(viejo.exists())
        self.assertEqual(edicion(viejo), "Datos al 2026-10-27")
        self.assertNotEqual(edicion(viejo), "Datos al 2026-10-20")
        self.assertEqual(edicion(self.carpeta / "ministerio-nuevo.html"), "Datos al 2026-10-27")


if __name__ == "__main__":
    unittest.main()
