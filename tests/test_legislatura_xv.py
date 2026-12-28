"""PR-1 «Legislatura: la XV, archivada»: constante única, la XV congelada,
lo que no es de la XV aparte (state/congreso_xvi.json), el histórico no da por
mirado un día que no respondió y las anclas de la ficha de provincia."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import build  # noqa: E402
import congreso_datos as cd  # noqa: E402
import elecciones as el  # noqa: E402
import provincias as pv  # noqa: E402
import senadores as sn  # noqa: E402


def censo_ficticio(n=350, alta="23/12/2026"):
    return {f"diputado ficticio {i}": {"nombre": f"Ficticio {i}, Diputado", "natural": f"Diputado Ficticio {i}",
                                       "slug": f"diputado-ficticio-{i}", "circunscripcion": "Madrid",
                                       "partido": "X", "grupo": "", "alta": alta} for i in range(n)}


def censo_xv():
    return json.loads((RAIZ / "curated" / "censo_xv.json").read_text(encoding="utf-8"))["censo"]


class Constante(unittest.TestCase):
    def test_valores(self):
        self.assertEqual((cd.LEG_NUMERO, cd.LEG_ROMANO, cd.LEG_NOMBRE, cd.LEG_RUTA),
                         (15, "XV", "XV Legislatura", "/Leg15/"))
        self.assertEqual(cd.INICIO_LEG15, cd.INICIO_LEG)

    def test_sin_literales_de_la_xv_en_el_codigo(self):
        for f in ("build.py", "congreso_datos.py", "elecciones.py", "votos_rdl.py", "decretos_ley.py", "preguntas.py"):
            lineas = [x for x in (RAIZ / f).read_text(encoding="utf-8").splitlines()
                      if not x.strip().startswith("#") and ('"' in x or "'" in x)]
            for lit in ("XV Legislatura", "Leg15", 'leg="XV"', "legislatura=XV",
                        "legislatura=15", "targetLegislatura=XV", "(en la XV,"):
                malas = [x.strip()[:80] for x in lineas if lit in x]
                self.assertEqual(malas, [], f"{f}: {lit}")

    def test_mismo_texto_que_antes(self):
        self.assertEqual(build.LEGISLATURA_DISUELTA, "XV Legislatura")
        self.assertEqual(
            build.AVISO_LEGISLATURA,
            '<p class="aviso-leg" role="note"><b>XVI Legislatura constituida.</b> '
            'Las Cortes de la XVI Legislatura se constituyeron el 23 de diciembre de 2026. '
            'Las 350 fichas de diputados publicadas corresponden a la XV Legislatura (archivo), '
            'a la espera de la proclamación oficial de electos por la Junta Electoral Central en el BOE. '
            '<a href="https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-20742" '
            'rel="noopener" target="_blank">Real Decreto 806/2026, de disolución y convocatoria</a></p>')
        self.assertIn("&_iniciativas_legislatura=XV&_iniciativas_id={exp}", __import__("preguntas").DETALLE)


class Separar(unittest.TestCase):
    def test_censo_ficticio_de_2026_12(self):
        self.assertTrue(cd.es_censo_posterior(censo_ficticio()))
        self.assertFalse(cd.es_censo_posterior(censo_xv()))
        self.assertFalse(cd.es_censo_posterior(dict(list(censo_xv().items())[:137])))   # Diputación Permanente
        self.assertFalse(cd.es_censo_posterior({}))

    def test_votaciones(self):
        vs = [{"url": "https://x/votaciones/Leg15/Sesion1/20260101/Votacion001/a.json"},
              {"url": "https://x/votaciones/Leg16/Sesion1/20270101/Votacion001/a.json"}]
        propias, otras = cd.separar_votaciones(vs)
        self.assertEqual([v["url"] for v in propias], [vs[0]["url"]])
        self.assertEqual([v["url"] for v in otras], [vs[1]["url"]])

    def test_intervenciones(self):
        self.assertTrue(cd.intervenciones_posteriores([{"SESION": "23/12/2026"}, {"SESION": "15/01/2027"}]))
        self.assertFalse(cd.intervenciones_posteriores([{"SESION": "02/10/2026"}, {"SESION": "15/01/2027"}]))
        self.assertFalse(cd.intervenciones_posteriores([]))

    def test_sin_tope_para_la_xv(self):
        det = {f"https://x/Leg15/S/2026{i:04d}/Votacion{i}": {"f": "2026-01-01", "s": 1, "n": i}
               for i in range(cd.DETALLE_MAX + 50)}
        det.update({f"https://x/Leg16/S/2027{i:04d}/Votacion{i}": {"f": "2027-01-01", "s": 1, "n": i}
                    for i in range(cd.DETALLE_MAX + 10)})
        estado = {"detalle": det}
        cd._podar_detalle(estado)
        self.assertEqual(sum(1 for u in estado["detalle"] if "/Leg15/" in u), cd.DETALLE_MAX + 50)
        self.assertEqual(sum(1 for u in estado["detalle"] if "/Leg16/" in u), cd.DETALLE_MAX)


class Cosecha(unittest.TestCase):
    """build.cosechar_congreso con un censo ficticio de 350 altas de 2026-12."""

    def test_censo_nuevo_va_aparte_y_la_xv_sigue(self):
        xv = censo_xv()
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "congreso.json").write_text(json.dumps({"esquema": 4, "censo": xv}), encoding="utf-8")
            v16 = [{"url": "https://x/votaciones/Leg16/Sesion1/20270110/Votacion001/a.json",
                    "datos": {"informacion": {"sesion": 1, "fecha": "10/1/2027", "numeroVotacion": 1},
                              "votaciones": [{"diputado": "Ficticio 1, Diputado", "grupo": "G", "voto": "Sí"}]}}]
            with mock.patch.object(build, "ESTADO", d), \
                 mock.patch.object(build, "ESTADO_CONGRESO", d / "congreso.json"), \
                 mock.patch.object(build, "ESTADO_CONGRESO_XVI", d / "congreso_xvi.json"), \
                 mock.patch.object(cd, "censo", lambda get, log: censo_ficticio()), \
                 mock.patch.object(cd, "votaciones_publicadas", lambda get, log: v16), \
                 mock.patch.object(cd, "cosechar_historico", lambda get, log, e: []), \
                 mock.patch.object(cd, "completar_detalle", lambda get, log, e: 0), \
                 mock.patch.object(cd, "intervenciones", lambda get, log: {}):
                fichas = build.cosechar_congreso()
            estado = json.loads((d / "congreso.json").read_text(encoding="utf-8"))
            siguiente = json.loads((d / "congreso_xvi.json").read_text(encoding="utf-8"))
        self.assertEqual(set(estado["censo"]), set(xv))                    # la XV no cambia
        self.assertEqual(len(fichas), 350)
        self.assertEqual({f["clave"] for f in fichas}, set(xv))            # se pintan las 350 de la XV
        self.assertNotIn("ficticio 1 diputado", estado.get("personas") or {})   # sin sumar contadores
        self.assertEqual(len(siguiente["censo"]), 350)
        self.assertIn("ficticio 1 diputado", siguiente["personas"])
        self.assertEqual(list(siguiente["vistas"]), [v16[0]["url"]])


class Historico(unittest.TestCase):
    def test_un_403_no_marca_el_dia(self):
        class R:
            text = "<html>sin votaciones</html>"

        def get(url, tries=1):
            return None if "targetDate=09/12/2026" in url else R()

        estado = {"dias_mirados": [d for d in cd._dias_laborables(cd.INICIO_LEG, cd.dt.date(2026, 12, 8))]}
        with mock.patch.object(cd.dt, "date", wraps=cd.dt.date) as fecha:
            fecha.today.return_value = cd.dt.date(2026, 12, 10)
            cd.cosechar_historico(get, lambda *_: None, estado)
        self.assertNotIn("09/12/2026", estado["dias_mirados"])
        self.assertIn("10/12/2026", estado["dias_mirados"])
        self.assertEqual(estado["dias_pendientes"], 1)


class Anclas(unittest.TestCase):
    def test_anclas_de_la_ficha(self):
        ids = [a for a, _ in el.ANCLAS_FICHA]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(pv.ANCLA_PREGUNTAS_FICHA, ids)
        self.assertIn(pv.ANCLA_BOE_FICHA, ids)
        self.assertIn(sn.ANCLA, ids)
        self.assertLess(ids.index("prov-reparto"), ids.index("prov-preguntas"))
        self.assertLess(ids.index("prov-boe"), ids.index("prov-faq"))
        fuentes = "".join((RAIZ / f).read_text(encoding="utf-8")
                          for f in ("elecciones.py", "votos_rdl.py", "provincias.py", "senadores.py"))
        for a in ids:
            self.assertTrue(f'id="{a}"' in fuentes or f'ANCLA' in fuentes, a)
        for a in ("elec-29n", "prov-reparto", "prov-faq", "prov-votos"):
            self.assertIn(f'id="{a}"', fuentes)


if __name__ == "__main__":
    unittest.main()
