import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build
import titulares_rotos as tr


OFICIAL_400 = (
    "Resolución de 26 de diciembre de 2025, de la Subsecretaría, por la que se publica "
    "la Adenda de prórroga y cuarta de modificación al Convenio entre la Mutualidad "
    "General de Funcionarios Civiles del Estado, O.A., el Instituto Social de las Fuerzas "
    "Armadas, O.A., la Mutualidad General Judicial, O.A., y la Gerencia Regional de Salud "
    "de Castilla y León, para la prestación en zonas rurales de determinados servicios "
    "sanitarios a los mutualistas y demás beneficiarios adscritos a entidades de seguro "
    "de asistencia sanitaria concertada con dichas mutualidades."
)
TITULAR_400 = "SE PUBLICA LA ADENDA DE PRÓRROGA Y CUARTA DE MODIFICACIÓN AL CONVENIO HASTA EL 31 DE DICIEMBRE DE 2025"
OFICIAL = "Orden de 20 de diciembre de 2025, por la que se prorroga un convenio."


def pieza(ref, titular, hasta="31 de diciembre de 2025", oficial=OFICIAL, **extra):
    s = {
        "ref": ref, "cat": "otros", "size": "sm", "headline": titular,
        "titulo_oficial": oficial, "standfirst": oficial,
        "dept": "MINISTERIO DE HACIENDA", "datos": {"hasta": hasta}, "body": [],
    }
    s.update(extra)
    return s


def preparar(piezas):
    dias = [{"id": "2026-01-07", "label": "7 ENE", "cortes": {},
             "boe": {"fechaISO": "2026-01-07", "stories": piezas}}]
    tr.corregir_dias(dias, build.titulo_oficial_de)
    for s in piezas:
        build._corregir_vigencia_render(s, dias[0])
    tr.corregir_dias(dias, build.titulo_oficial_de, candidatos=tr.vigencia_con_fecha)
    return dias


def paginas(dias, tmp):
    root = Path(tmp)
    data, normas = root / "data", root / "normas"
    data.mkdir(exist_ok=True)
    normas.mkdir(exist_ok=True)
    with mock.patch.object(build, "DATA_DIR", data), \
         mock.patch.object(build, "NORMAS_DIR", normas), \
         mock.patch.object(build, "_indice_normas", lambda *a, **k: None), \
         mock.patch("requests.sessions.Session.request",
                    side_effect=AssertionError("red prohibida en tests")):
        build.renderizar_normas(dias, todos=dias)
    return {
        p.stem: BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser")
        for p in normas.glob("BOE-*.html")
    }


class TitularesVigencia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corregida = pieza("BOE-A-2026-400", TITULAR_400, oficial=OFICIAL_400)
        cls.conservada = pieza(
            "BOE-A-2026-26225", "ASTURIAS DISPONDRÁ DE MÁS TIEMPO PARA TERMINAR LAS OBRAS",
            headline_determinista="CAMBIA EL CONVENIO CON ASTURIAS HASTA EL 30 DE JUNIO",
            redaccion_ia=True)
        cls.intacto = pieza("BOE-A-2026-999991", "EL CONVENIO SE PRORROGA HASTA EL 31 DE DICIEMBRE DE 2027",
                            hasta="31 de diciembre de 2027")
        cls.oculta = pieza("BOE-A-2026-24701", "EL GOBIERNO PRORROGA A 2027 EL IMPUESTO",
                           datos={"desde": "1 de enero de 2027", "hasta": "31 de diciembre de 2026"})
        cls.sin_fecha = pieza("BOE-A-2026-999992", "SE PUBLICA UNA NORMA", datos={})
        cls.dias = preparar([cls.corregida, cls.conservada, cls.intacto, cls.oculta, cls.sin_fecha])
        cls.tmp = tempfile.TemporaryDirectory()
        cls.p = paginas(cls.dias, cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_400_muestra_titulo_oficial_y_contexto(self):
        p = self.p["BOE-A-2026-400"]
        h = p.select_one(".norma h1")
        self.assertEqual(h.get_text(), OFICIAL_400)
        self.assertIn("titular-oficial", h["class"])
        self.assertIn(tr.clase_tamano(OFICIAL_400), h["class"])
        e = p.select_one(".norma .entradilla")
        self.assertIn("contexto-oficial", e["class"])
        self.assertEqual(e.get_text(), build.contexto_titulo_oficial(self.corregida, self.dias[0]))
        self.assertNotIn(OFICIAL_400, e.get_text())
        self.assertIn("31 de diciembre de 2029", p.select_one(".norma dl.ficha").get_text())

    def test_titular_afectado_sin_fecha_conserva_la_reescritura(self):
        p = self.p["BOE-A-2026-26225"]
        self.assertEqual(p.select_one(".norma h1").get_text(),
                         "ASTURIAS DISPONDRÁ DE MÁS TIEMPO PARA TERMINAR LAS OBRAS")
        self.assertNotIn("titular-oficial", p.select_one(".norma h1")["class"])
        self.assertEqual(p.select_one(".norma .entradilla").get_text(), OFICIAL)
        self.assertIn("consúltala en el texto del BOE", p.select_one(".norma dl.ficha").get_text())

    def test_ficha_no_afectada_no_cambia(self):
        p = self.p["BOE-A-2026-999991"]
        self.assertEqual(p.select_one(".norma h1").get_text(),
                         "EL CONVENIO SE PRORROGA HASTA EL 31 DE DICIEMBRE DE 2027")
        self.assertNotIn("headline_fragmento", self.intacto)
        f = p.select_one(".norma dl.ficha")
        self.assertIn("31 de diciembre de 2027", f.get_text())
        self.assertNotIn("consúltala en el texto del BOE", f.get_text())
        self.assertNotIn("consúltala en el texto del BOE",
                         self.p["BOE-A-2026-999992"].select_one(".norma dl.ficha").get_text())

    def test_vigencia_oculta_enlaza_al_boe(self):
        for ref in ("BOE-A-2026-24701", "BOE-A-2026-26225"):
            with self.subTest(ref=ref):
                f = self.p[ref].select_one(".norma dl.ficha")
                dt = next(x for x in f.find_all("dt") if x.get_text() == "Vigencia")
                link = dt.find_next_sibling("dd").find("a")
                self.assertEqual(link.get_text(), "consúltala en el texto del BOE")
                self.assertEqual(link["href"], f"https://www.boe.es/diario_boe/txt.php?id={ref}")
        self.assertEqual(self.p["BOE-A-2026-24701"].select_one(".norma h1").get_text(), OFICIAL)
        self.assertNotIn("consúltala", self.p["BOE-A-2026-400"].select_one(".norma dl.ficha").get_text())

        s = pieza("BOE-A-2026-999993", "PRÓRROGA", datos={"desde": "1 de enero de 2027",
                                                         "hasta": "31 de diciembre de 2026"})
        original = copy.deepcopy(s)
        d = {"id": "2026-01-07", "boe": {"fechaISO": "2026-01-07", "stories": [s]}}
        self.assertIn("consúltala en el texto del BOE", build._ficha_filas(s, d))
        self.assertEqual(s, original)

    def test_extracciones_nuevas_conservan_el_estado(self):
        casos = [
            ("Con efectos desde el 1 de enero de 2027, cambia el impuesto. "
             "El plazo termina hasta el 31 de diciembre de 2026.", "oculta"),
        ]
        for texto, estado in casos:
            d = build.datos_clave(texto)
            self.assertEqual(d.get("vigencia_cambio"), estado)
            s = pieza("BOE-A-2026-999994", "EL CONVENIO CAMBIA HASTA EL 31 DE DICIEMBRE", datos=d)
            dias = preparar([s])
            self.assertEqual(s["headline"], OFICIAL)
            self.assertIn("consúltala en el texto del BOE", build._ficha_filas(s, dias[0]))

    def test_deteccion_de_fechas_y_anios(self):
        for t in ("HASTA EL 31 DE DICIEMBRE DE 2025", "HASTA EL 15 DE DICIEMBRE",
                  "PRESUPUESTOS PARA 2026", "HASTA EL 31/12/2025", "PLAN 2026-2030",
                  "LEY 4/2025, DE PRUEBA", "A PARTIR DE 2027."):
            with self.subTest(t=t):
                self.assertTrue(tr.contiene_fecha_o_anio(t))
        for t in ("SE PRORROGA EL CONVENIO", "AYUDAS: 2.026 EUROS",
                  "AYUDAS: 2026 EUROS", "AYUDAS: 1.000.000,00 EUROS",
                  "EL CONVENIO SE PRORROGA UN AÑO", "AUTOPISTA AP-68",
                  "SERVICIOS DE 60 DÍAS"):
            with self.subTest(t=t):
                self.assertFalse(tr.contiene_fecha_o_anio(t))

    def test_render_general_aplica_la_regla_despues_de_la_vigencia(self):
        import inspect
        fuente = inspect.getsource(build.renderizar)
        self.assertLess(fuente.index("if _corregir_vigencia_render("),
                        fuente.index("candidatos=titulares_rotos.vigencia_con_fecha"))


if __name__ == "__main__":
    unittest.main()
