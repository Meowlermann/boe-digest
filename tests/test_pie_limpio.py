"""PR-U2: pie común limpio en dos líneas y detalle completo en /aviso-legal.html."""
import pathlib
import re
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import verificar as v  # noqa: E402

PLANTILLAS = ("template.html", "template_archivo.html", "template_edicion.html", "template_norma.html")
AGENCIA = "Agencia Estatal Boletín Oficial del Estado"
LINEA_1 = ('Basado en datos de la <a class="srclink" href="https://www.boe.es" rel="noopener" '
           'target="_blank">Agencia Estatal Boletín Oficial del Estado</a> y del '
           '<a class="srclink" href="https://www.congreso.es" rel="noopener" target="_blank">'
           'Congreso de los Diputados</a>.')
LINEA_2 = "Medio no oficial. Fuentes, condiciones de reutilización y elaboración propia, en el aviso legal."
RETIRADAS = (
    "En las citas literales, entre comillas",
    "Elaboración propia: resúmenes, titulares, clasificaciones, cifras agregadas y rankings.",
    "que no participan en él ni lo respaldan",
    "los textos consolidados de legislación tienen carácter meramente informativo. No es asesoramiento",
)


def pie(texto: str) -> str:
    m = re.search(r"<footer>(.*?)</footer>", texto, re.S)
    assert m, "sin pie"
    return m.group(1)


class PieLimpio(unittest.TestCase):
    def test_atribucion_en_dos_lineas_y_una_sola_mencion(self):
        for t in PLANTILLAS:
            with self.subTest(plantilla=t):
                p = pie((RAIZ / t).read_text(encoding="utf-8"))
                self.assertEqual(p.count(AGENCIA), 1)
                lineas = [l.strip() for l in p.split("<br>")]
                self.assertIn(LINEA_1, lineas)
                self.assertIn(LINEA_2, lineas)
                self.assertEqual(lineas.index(LINEA_2), lineas.index(LINEA_1) + 1)
                for frase in RETIRADAS:
                    self.assertNotIn(frase, p)

    def test_mismo_pie_de_atribucion_en_todas_las_plantillas(self):
        bloques = set()
        for t in PLANTILLAS:
            p = pie((RAIZ / t).read_text(encoding="utf-8"))
            bloques.add(LINEA_1 in p and LINEA_2 in p)
        self.assertEqual(bloques, {True})

    def test_atribucion_del_boe_y_boletin_siguen_cumpliendo(self):
        for t in PLANTILLAS:
            with self.subTest(plantilla=t):
                html = (RAIZ / t).read_text(encoding="utf-8")
                self.assertEqual(v.problemas_atribucion(html), [])
                self.assertEqual(v.problemas_boletin(html), [])

    def test_sin_enlace_nuevo_en_la_segunda_linea(self):
        # El enlace a /aviso-legal.html sigue siendo el de la fila de enlaces del pie.
        for t in PLANTILLAS:
            with self.subTest(plantilla=t):
                p = pie((RAIZ / t).read_text(encoding="utf-8"))
                self.assertNotIn("<a", LINEA_2)
                self.assertIn('href="/aviso-legal.html"', p)

    def test_lema_ia_se_conserva(self):
        for t in PLANTILLAS:
            with self.subTest(plantilla=t):
                self.assertIn("redactados con IA a partir del BOE; el texto oficial está enlazado.",
                              pie((RAIZ / t).read_text(encoding="utf-8")))


class DetalleEnAvisoLegal(unittest.TestCase):
    def test_detalle_completo_movido_al_aviso(self):
        import paginas_fijas as pf
        aviso = " ".join(pf.AVISO_LEGAL.split())
        for frase in (
            "Basado en datos de la",
            "Fuente de los datos: Agencia Estatal Boletín Oficial del",
            "Elaboración propia: resúmenes, titulares, clasificaciones, cifras agregadas y rankings.",
            "Cada pieza enlaza al documento oficial e indica su fecha de publicación",
            "En las citas literales, entre comillas, la fuente de los datos es la Agencia Estatal",
            "Este es un medio no oficial, sin relación con la Agencia Estatal Boletín Oficial del Estado",
            "textos consolidados de legislación tienen carácter",
            "No es asesoramiento legal ni fiscal.",
            "condiciones de reutilización",
        ):
            with self.subTest(frase=frase):
                self.assertIn(frase, aviso)
        self.assertEqual(pf.REVISION_AVISO, "2026-12-28")


if __name__ == "__main__":
    unittest.main()
