import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402
import titulares_rotos as tr  # noqa: E402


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
        self.assertEqual(tr.titular_visible(roto, OFICIAL_27598), OFICIAL_27598)

        roto2 = "INDUSTRIA Y DE FOMENTO EMPRESARIAL"
        self.assertEqual(tr.motivo_fragmento(roto2), "cola «y de»")
        nuevo2 = tr.titular_visible(roto2, OFICIAL_27601)
        self.assertEqual(nuevo2, OFICIAL_27601)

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

    def test_no_reescribe_si_no_hay_titulo_oficial(self):
        roto = "INDUSTRIA Y DE FOMENTO EMPRESARIAL"
        self.assertEqual(tr.titular_visible(roto, ""), roto)


class FichasConTituloOficial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ruta = Path(__file__).parent / "referencias_boe" / "titulares_sustituidos_195.json"
        cls.casos = json.loads(ruta.read_text(encoding="utf-8"))
        historias = []
        cls.esperados = {}
        for c in cls.casos:
            if c["ref"] in cls.esperados:
                continue
            cls.esperados[c["ref"]] = c["oficial"]
            historias.append({
                "ref": c["ref"], "cat": "otros", "size": "sm",
                "headline": c["antes"], "titulo_oficial": c["oficial"],
                "standfirst": c["oficial"], "dept": "MINISTERIO DE HACIENDA",
                "body": [],
            })
        cls.buena = {
            "ref": "BOE-A-2026-1", "cat": "otros", "size": "sm",
            "headline": "NAVARRA APRUEBA UNA LEY FORAL PARA IMPULSAR SU INDUSTRIA",
            "titulo_oficial": OFICIAL_27601, "standfirst": OFICIAL_27601,
            "dept": "COMUNIDAD FORAL DE NAVARRA", "body": [],
        }
        historias.append(cls.buena)
        dias = [{"id": "2026-02-23", "label": "23 FEB", "cortes": {},
                 "boe": {"fechaISO": "2026-02-23", "stories": historias}}]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, normas = root / "data", root / "normas"
            data.mkdir()
            normas.mkdir()
            with mock.patch.object(build, "DATA_DIR", data), \
                 mock.patch.object(build, "NORMAS_DIR", normas), \
                 mock.patch.object(build, "_indice_normas", lambda *a, **k: None), \
                 mock.patch("requests.sessions.Session.request",
                            side_effect=AssertionError("red prohibida en tests")):
                tr.corregir_dias(dias, build.titulo_oficial_de)
                build.renderizar_normas(dias, todos=dias)
            cls.paginas = {
                p.stem: BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser")
                for p in normas.glob("BOE-*.html")
            }

    def test_titular_coincide_exactamente_con_titulo_oficial(self):
        self.assertTrue(self.esperados)
        for ref, oficial in self.esperados.items():
            with self.subTest(ref=ref):
                self.assertIn(ref, self.paginas)
                self.assertEqual(self.paginas[ref].select_one(".norma h1").get_text(), oficial)

    def test_entradilla_no_repite_el_titulo_oficial(self):
        for ref, oficial in self.esperados.items():
            with self.subTest(ref=ref):
                entradilla = self.paginas[ref].select_one(".norma .entradilla").get_text()
                self.assertNotIn(oficial.casefold().rstrip("."), entradilla.casefold())
                self.assertEqual(
                    entradilla,
                    "Ministerio de Hacienda · Publicado: lunes, 23 de febrero de 2026",
                )

    def test_conserva_la_reescritura_correcta(self):
        pagina = self.paginas["BOE-A-2026-1"]
        self.assertEqual(pagina.select_one(".norma h1").get_text(), self.buena["headline"])
        self.assertEqual(pagina.select_one(".norma .entradilla").get_text(), OFICIAL_27601)


if __name__ == "__main__":
    unittest.main()
