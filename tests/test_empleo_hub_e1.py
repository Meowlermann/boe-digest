"""PR-E1 «Empleo: hub en lenguaje llano, ligero e indexable». Sin red."""
import datetime as dt
import pathlib
import re
import sys
import tempfile
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import empleo as em  # noqa: E402
import sitemap as sm  # noqa: E402
from test_empleo import h_prueba  # noqa: E402

S = "https://terceracamara.es/"
PROVS = ["madrid", "barcelona", "sevilla", "malaga", "valencia-valencia", "zaragoza", "granada", "murcia",
         "coruna-a", "asturias", "cadiz", "toledo", "burgos", "leon", "soria"]
DEPTS = ["MINISTERIO DEL INTERIOR", "MINISTERIO DE CULTURA", "ADMINISTRACIÓN LOCAL", "UNIVERSIDADES"]
TITULOS = ["Resolución de {d}, por la que se convoca proceso selectivo para ingreso, por el sistema de "
           "concurso-oposición, en la Escala de Técnicos número {i}.",
           "Resolución de {d}, por la que se aprueba la relación de admitidos y excluidos número {i}.",
           "Resolución de {d}, por la que se convoca concurso específico para la provisión de puestos {i}."]


def estado_grande(n=900, hoy=dt.date(2026, 12, 22)):
    regs = {}
    for i in range(n):
        f = (hoy - dt.timedelta(days=i % 60)).isoformat()
        regs[f"BOE-A-2026-{30000 + i}"] = {
            "dept": DEPTS[i % len(DEPTS)], "epi": "Personal funcionario", "fecha": f,
            "prov": [PROVS[(i // 3) % len(PROVS)]], "tipo": ("convocatoria", "admitidos", "provision")[i % 3],
            "titulo": TITULOS[i % 3].format(d=f, i=i)}
    return {"version": em.VERSION, "dias": {}, "registros": regs}


class Hub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.carpeta = pathlib.Path(cls.tmp.name) / "empleo"
        h, _ = h_prueba(cls.carpeta, hoy="2026-12-22")
        cls.salidas = em.generar_paginas(h, estado_grande())
        cls.idx = (cls.carpeta / "index.html").read_text(encoding="utf-8")
        cls.cuerpo = next(l for l in cls.idx.splitlines() if l.startswith("CUERPO="))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_peso_menor_de_75_kb(self):
        self.assertLess(len(self.idx.encode("utf-8")), 75_000)

    def test_ultimas_entre_40_y_50_y_pocos_enlaces_al_boe(self):
        filas = re.findall(r'<li class="em-fila[ "]', self.cuerpo)
        self.assertTrue(40 <= len(filas) <= 50, len(filas))
        self.assertLess(len(re.findall(r'href="https://www\.boe\.es', self.cuerpo)), 60)

    def test_estatales_primero(self):
        conv = [r for r in em._regs(estado_grande(), "2026-12-22", 90) if r["tipo"] == "convocatoria"]
        ult = em.portada_ultimas(conv)
        self.assertEqual(len(ult), em.PORTADA_ULTIMAS)
        self.assertGreaterEqual(sum(em.es_estatal(r) for r in ult), min(em.PORTADA_ESTATALES,
                                                                         sum(em.es_estatal(r) for r in conv)))
        self.assertEqual(ult, sorted(ult, key=lambda r: (r["fecha"], r["id"], r["titulo"]), reverse=True))

    def test_encabezados_en_lenguaje_llano(self):
        for jerga in ("Convocatorias de procesos selectivos", "Provisión de puestos (concursos",
                      "Cómo leer las cifras", " de 1822)", "(300 de"):
            self.assertNotIn(jerga, self.idx)
        self.assertIn("Oposiciones y otras convocatorias de plazas", self.cuerpo)
        self.assertIn("Traslados y puestos para personal fijo", self.cuerpo)
        self.assertEqual(em.ETIQUETA_TIPO["convocatoria"], em.ETIQUETA_PROVINCIA["convocatoria"])
        self.assertEqual(em.ETIQUETA_TIPO["provision"], em.ETIQUETA_PROVINCIA["provision"])

    def test_doce_provincias_visibles_fuera_de_details(self):
        i = self.cuerpo.index('<section aria-labelledby="provincias">')
        bloque = self.cuerpo[i:self.cuerpo.index("</section>", i)]
        self.assertNotIn("<details", bloque)
        self.assertNotIn("em-card", bloque)
        provs = re.findall(r'href="provincia-([a-z0-9-]+)\.html"', bloque)
        self.assertEqual(len(provs), em.PROVINCIAS_TOP)
        self.assertIn("madrid", provs)
        for enlace in (em.ENLACE_PROVINCIAS, em.ENLACE_ORGANISMOS, em.RSS_EMPLEO):
            self.assertIn(f'href="{enlace}"', bloque)
        # Antes de que aparezca cualquier <details> en la página.
        self.assertLess(i, self.cuerpo.find("<details") if "<details" in self.cuerpo else len(self.cuerpo))

    def test_sin_fechas_calculadas(self):
        self.assertNotRegex(self.cuerpo, r"(?i)termina el|quedan \d+ d[ií]as|fin de plazo:")


class Tribunales(unittest.TestCase):
    T = ("Resolución de 16 de diciembre de 2026, de la Universidad de Málaga, por la que se modifica la "
         "composición de Comisión evaluadora del concurso de acceso a plazas de cuerpos docentes "
         "universitarios, convocado por Resolución de 15 de septiembre de 2026.")

    def test_comision_evaluadora_BOE_A_2026_26853(self):
        self.assertEqual(em.tipo(self.T, "Cuerpos docentes universitarios"), "tribunal")

    def test_comision_de_seleccion_y_variantes(self):
        for t in ("por la que se modifica la composición de la Comisión de selección del proceso",
                  "por la que se nombra la Comisión evaluadora del concurso de acceso",
                  "por la que se modifica la composición del Tribunal calificador"):
            self.assertEqual(em.tipo(t), "tribunal", t)

    def test_convocatoria_sigue_siendo_convocatoria(self):
        self.assertEqual(em.tipo("por la que se convoca concurso de acceso a plazas de cuerpos docentes "
                                 "universitarios"), "convocatoria")

    def test_estado_antiguo_se_reclasifica_al_pintar(self):
        e = {"version": em.VERSION, "dias": {}, "registros": {"BOE-A-2026-26853": {
            "dept": "UNIVERSIDADES", "epi": "Cuerpos docentes universitarios", "fecha": "2026-12-22",
            "prov": ["malaga"], "tipo": "convocatoria", "titulo": self.T}}}
        self.assertEqual(em._regs(e, "2026-12-22", 90)[0]["tipo"], "tribunal")


class SitemapEmpleo(unittest.TestCase):
    def test_sitemap_empleo_en_el_indice(self):
        e = [{"url": S, "lastmod": "2026-12-22"}, {"url": S + "empleo/", "lastmod": "2026-12-22"},
             {"url": S + "diputados/", "lastmod": "2026-12-20"}]
        e += [{"url": S + f"empleo/provincia-{p}.html", "lastmod": "2026-12-21"} for p in PROVS]
        f = sm.generar(e, S)
        self.assertIn("sitemap-empleo.xml", f)
        self.assertIn(f"<loc>{S}sitemap-empleo.xml</loc>", f["sitemap.xml"])
        locs = re.findall(r"<loc>([^<]+)</loc>", f["sitemap-empleo.xml"])
        self.assertEqual(len(locs), 1 + len(PROVS))
        self.assertIn(S + "empleo/", locs)
        for otro in ("sitemap-prioritario.xml", "sitemap-otros.xml"):
            self.assertNotIn("/empleo/", f.get(otro, ""))


class Anulaciones(unittest.TestCase):
    """Informe 67 (A1): lo que deja sin efecto una convocatoria no es una oferta abierta."""
    REGS = {
        "BOE-A-2026-26848": "Resolución de 18 de diciembre de 2026, del Ayuntamiento de Casas de los Pinos (Cuenca), "
                            "que deja sin efecto la de 27 de noviembre de 2026, referente a la convocatoria para "
                            "proveer varias plazas.",
        "BOE-A-2026-26847": "Resolución de 18 de diciembre de 2026, del Ayuntamiento de Gines (Sevilla), que deja "
                            "sin efecto la de 10 de diciembre de 2026, referente a la convocatoria para proveer una plaza.",
    }

    def estado(self):
        e = estado_grande(60)
        for k, t in self.REGS.items():
            e["registros"][k] = {"dept": "ADMINISTRACIÓN LOCAL", "epi": "Personal funcionario y laboral",
                                 "fecha": "2026-12-22", "prov": ["sevilla"], "tipo": "convocatoria", "titulo": t}
        return e

    def test_fuera_de_las_abiertas_y_marcadas(self):
        regs = em._regs(self.estado(), "2026-12-22", 90)
        for k in self.REGS:
            r = next(x for x in regs if x["id"] == k)
            self.assertNotEqual(r["tipo"], "convocatoria", k)
            self.assertNotIn(k, [x["id"] for x in em.portada_ultimas(regs)])
            self.assertTrue(em.anulada(r, "Convocatoria para proveer una plaza.").startswith("Anulada: "))
        with tempfile.TemporaryDirectory() as d:
            carpeta = pathlib.Path(d) / "empleo"
            h, _ = h_prueba(carpeta, hoy="2026-12-22")
            em.generar_paginas(h, self.estado())
            idx = (carpeta / "index.html").read_text(encoding="utf-8")
            i = idx.index('id="p-convocatoria"')
            abiertas = idx[i:idx.index("</section>", i)]
            for k in self.REGS:
                self.assertNotIn(k, abiertas)
            prov = (carpeta / "provincia-sevilla.html").read_text(encoding="utf-8")
            self.assertIn("Anulada: ", prov)


class SinJerga(Hub):
    def test_sin_jerga_residual(self):
        for jerga in ("II.B", "epígrafe", "Atom", "sumario", "nombradas en los títulos", "boletín"):
            self.assertNotIn(jerga, self.idx, jerga)

    def test_provincias_lo_primero_y_acceso_a_todas(self):
        self.assertLess(self.cuerpo.index('id="provincias"'), self.cuerpo.index("tr-ix-em-resumen"))
        self.assertRegex(self.cuerpo, r'class="em-prov-todas"><a href="/empleo/provincias\.html">[^<]*Ver las \d+ provincias →</a>')


if __name__ == "__main__":
    unittest.main()
