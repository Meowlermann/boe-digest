"""Cortes: investidura y Gobierno en funciones. Datos ficticios, sin red."""
import datetime as dt
import importlib.util
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import build  # noqa: E402
import investidura as inv  # noqa: E402
import legislatura as leg  # noqa: E402
import sitemap  # noqa: E402

RD = "Real Decreto 9001/2026, de 27 de noviembre, de prueba ficticia."
RDL = "Real Decreto-ley 9002/2026, de 1 de diciembre, de prueba ficticia."


def dia(fecha, *stories):
    return {"id": fecha, "boe": {"fechaISO": fecha, "stories": [
        {"ref": f"BOE-A-2026-{n}", "titulo_oficial": t} for n, t in stories]}}


def verificador():
    spec = importlib.util.spec_from_file_location("verificar_inv", RAIZ / "tools" / "verificar.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Filtro(unittest.TestCase):
    def test_fecha_inclusiva_y_tipos(self):
        dias = [
            dia("2026-11-28", (1, RD), (2, RDL)),
            dia("2026-11-29", (3, RD)),
            dia("2026-12-02", (4, RDL),
                (5, "Real Decreto Legislativo 1/2026, de 1 de diciembre, ficticio."),
                (6, "Orden de 1 de diciembre de 2026, que modifica el Real Decreto 1/2020."),
                (7, "Corrección de errores del Real Decreto 9001/2026."),
                (8, "Resolución de 1 de diciembre de 2026, por la que se publica la convalidación del Real Decreto-ley 9002/2026."),
                (9, "Ley 1/2026, de 1 de diciembre, ficticia."),
                (10, "Decreto 1/2026, de 1 de diciembre, ficticio.")),
        ]
        r = inv.seleccionar(dias)
        self.assertEqual([x["id"] for x in r], ["BOE-A-2026-4", "BOE-A-2026-3"])
        self.assertEqual([x["tipo"] for x in r], [inv.RDL, inv.RD])

    def test_fecha_de_publicacion_no_de_aprobacion(self):
        d = dia("2026-12-01", (1, RD))
        d["boe"]["fechaISO"] = "2026-11-28"
        self.assertEqual(inv.seleccionar([d]), [])
        r = inv.seleccionar([dia("2026-11-30", (1, RD))])
        self.assertEqual(r[0]["fecha"], "2026-11-30")

    def test_determinista_sin_duplicados(self):
        a = dia("2026-11-30", (1, RD), (2, RDL))
        b = dia("2026-12-03", (3, RD))
        comp = [{"id": "BOE-A-2026-1", "fecha": "2026-11-30", "titulo": RD, "rango": "Real Decreto"},
                {"id": "BOE-A-2026-4", "fecha": "2026-12-04", "titulo": RD}]
        r = inv.seleccionar([a, b], comp)
        self.assertEqual(r, inv.seleccionar([b, a], comp))
        self.assertEqual([x["id"] for x in r],
                         ["BOE-A-2026-4", "BOE-A-2026-3", "BOE-A-2026-2", "BOE-A-2026-1"])

    def test_descarta_datos_invalidos_y_rangos_distintos(self):
        comp = [
            {"id": "otro", "fecha": "2026-12-01", "titulo": RD},
            {"id": "BOE-A-2026-1", "fecha": "2026-02-30", "titulo": RD},
            {"id": "BOE-A-2026-2", "fecha": None, "titulo": RD},
            {"id": "BOE-A-2026-3", "fecha": "2026-12-01", "titulo": RD, "rango": "Orden"},
        ]
        self.assertEqual(inv.seleccionar(None, comp), [])

    def test_carga_fuentes_complementarias(self):
        with tempfile.TemporaryDirectory() as t:
            raiz = pathlib.Path(t)
            (raiz / "state").mkdir()
            (raiz / "data" / "semanas").mkdir(parents=True)
            for n, nombre in enumerate(("nombramientos", "provincias", "empleo"), 1):
                (raiz / "state" / f"{nombre}.json").write_text(json.dumps({
                    "registros": {f"BOE-A-2026-{n}": {"fecha": "2026-12-01", "titulo": RD}}
                }), encoding="utf-8")
            (raiz / "data" / "semanas" / "2026-S49.json").write_text(json.dumps({
                "secciones": {"normas": [{"ref": "BOE-A-2026-4", "fecha": "2026-12-02",
                                         "titulo": RDL, "rango": "Real Decreto-ley"}]}
            }), encoding="utf-8")
            r = inv.seleccionar([], inv.cargar_complementarios(raiz))
            self.assertEqual(len(r), 4)
            (raiz / "state" / "empleo.json").write_text("{roto", encoding="utf-8")
            logs = []
            r = inv.seleccionar([], inv.cargar_complementarios(raiz, log=logs.append))
            self.assertEqual(len(r), 3)
            self.assertTrue(logs)

    def test_sin_datos(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(inv.cargar_complementarios(pathlib.Path(t)), [])
        self.assertEqual(inv.seleccionar([], []), [])


class Pagina(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = pathlib.Path(self.tmp.name)
        (self.raiz / "normas").mkdir()
        (self.raiz / "normas" / "BOE-A-2026-1.html").write_text("ficha", encoding="utf-8")

        def pagina(plantilla, carpeta, nombre, frag):
            carpeta.mkdir(exist_ok=True)
            texto = plantilla
            for k, v in frag.items():
                texto = texto.replace(f"__SSR_{k}__", v)
            (carpeta / nombre).write_text(texto, encoding="utf-8")

        self.h = {"raiz": self.raiz, "site_url": "https://terceracamara.es/",
                  "pagina_suelta": pagina,
                  "plantilla": (RAIZ / "template_norma.html").read_text(encoding="utf-8"),
                  "fmt_date_es": lambda x: x,
                  "jsonld_script": lambda x: ""}

    def generar(self, dias=None, valor="constituidas"):
        if dias is None:
            dias = [dia("2026-11-30", (1, RD), (2, RDL))]
        entradas = inv.generar_paginas(self.h, dias, [], valor=valor)
        html = (self.raiz / "investidura" / "index.html").read_text(encoding="utf-8")
        return entradas, BeautifulSoup(html, "html.parser")

    def test_generacion_y_sitemap(self):
        entradas, s = self.generar()
        self.assertEqual(entradas, [{"url": "https://terceracamara.es/investidura/", "lastmod": "2026-12-28"}])
        self.assertEqual(s.h1.get_text(), "Investidura y Gobierno en funciones")
        self.assertEqual(s.select_one('link[rel="canonical"]')["href"], "https://terceracamara.es/investidura/")
        self.assertIsNotNone(s.select_one('nav.miga [aria-current="page"]'))
        self.assertEqual([h.get_text() for h in s.select(".inv-pagina h2")],
                         ["Camino a la investidura", "Gobierno en funciones"])
        xml = "".join(sitemap.generar(entradas, "https://terceracamara.es/").values())
        self.assertIn("<loc>https://terceracamara.es/investidura/</loc>", xml)
        publicables = (RAIZ / "tools" / "publicables.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("investidura", publicables)
        self.assertIn("/investidura/", (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines())
        self.assertIn("investidura", verificador().CARPETAS_CON_MIGA)

    def test_cita_literal_articulo_99(self):
        _, s = self.generar()
        q = s.select_one("#cita-99")
        self.assertEqual([p.get_text() for p in q.find_all("p")], [
            "1. Después de cada renovación del Congreso de los Diputados, y en los demás supuestos constitucionales en que así proceda, el Rey, previa consulta con los representantes designados por los Grupos políticos con representación parlamentaria, y a través del Presidente del Congreso, propondrá un candidato a la Presidencia del Gobierno.",
            "2. El candidato propuesto conforme a lo previsto en el apartado anterior expondrá ante el Congreso de los Diputados el programa político del Gobierno que pretenda formar y solicitará la confianza de la Cámara.",
            "3. Si el Congreso de los Diputados, por el voto de la mayoría absoluta de sus miembros, otorgare su confianza a dicho candidato, el Rey le nombrará Presidente. De no alcanzarse dicha mayoría, se someterá la misma propuesta a nueva votación cuarenta y ocho horas después de la anterior, y la confianza se entenderá otorgada si obtuviere la mayoría simple.",
            "4. Si efectuadas las citadas votaciones no se otorgase la confianza para la investidura, se tramitarán sucesivas propuestas en la forma prevista en los apartados anteriores.",
            "5. Si transcurrido el plazo de dos meses, a partir de la primera votación de investidura, ningún candidato hubiere obtenido la confianza del Congreso, el Rey disolverá ambas Cámaras y convocará nuevas elecciones con el refrendo del Presidente del Congreso.",
        ])
        self.assertIsNotNone(s.select_one('a[href="https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229#a99"]'))

    def test_cita_literal_articulo_21(self):
        _, s = self.generar()
        ps = [p.get_text() for p in s.select("#cita-21 p")]
        self.assertEqual(ps, [
            "2. El Gobierno cesante continúa en funciones hasta la toma de posesión del nuevo Gobierno, con las limitaciones establecidas en esta Ley.",
            "3. El Gobierno en funciones facilitará el normal desarrollo del proceso de formación del nuevo Gobierno y el traspaso de poderes al mismo y limitará su gestión al despacho ordinario de los asuntos públicos, absteniéndose de adoptar, salvo casos de urgencia debidamente acreditados o por razones de interés general cuya acreditación expresa así lo justifique, cualesquiera otras medidas.",
            "4. El Presidente del Gobierno en funciones no podrá ejercer las siguientes facultades:",
            "a) Proponer al Rey la disolución de alguna de las Cámaras, o de las Cortes Generales.",
            "b) Plantear la cuestión de confianza.",
            "c) Proponer al Rey la convocatoria de un referéndum consultivo.",
            "5. El Gobierno en funciones no podrá ejercer las siguientes facultades:",
            "a) Aprobar el Proyecto de Ley de Presupuestos Generales del Estado.",
            "b) Presentar proyectos de ley al Congreso de los Diputados o, en su caso, al Senado.",
            "6. Las delegaciones legislativas otorgadas por las Cortes Generales quedarán en suspenso durante todo el tiempo que el Gobierno esté en funciones como consecuencia de la celebración de elecciones generales.",
        ])
        for url in ("https://www.boe.es/buscar/act.php?id=BOE-A-1997-25336#a21",
                    "https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229#a101"):
            self.assertIsNotNone(s.find("a", href=url))

    def test_sin_fechas_limite_calculadas(self):
        for e in leg.ESTADOS:
            _, s = self.generar(valor=e)
            c = s.select_one(".inv-pagina")
            texto = c.get_text(" ", strip=True)
            fechas = {t["datetime"] for t in c.select("time[datetime]")}
            self.assertTrue(fechas <= {"2026-11-29", "2026-11-30", "2026-12-23"}, fechas)
            self.assertNotRegex(texto.lower(), r"fecha límite|fecha limite|límite el|como máximo el|antes del|vence el")
            self.assertNotIn("31 de enero de 2027", texto)
            self.assertNotIn("31/01/2027", texto)
            literales = set(re.findall(r"\d{1,2} de [a-z]+ de \d{4}", texto))
            self.assertTrue(literales <= {"29 de noviembre de 2026", "23 de diciembre de 2026"}, literales)
        src = (RAIZ / "investidura.py").read_text(encoding="utf-8")
        self.assertNotIn("timedelta", src)
        self.assertNotIn("relativedelta", src)

    def test_enlaces_y_tablas(self):
        _, s = self.generar()
        uno = s.select_one('tr[data-id="BOE-A-2026-1"]')
        dos = s.select_one('tr[data-id="BOE-A-2026-2"]')
        self.assertIsNotNone(uno.find("a", href="/normas/BOE-A-2026-1.html"))
        self.assertIsNotNone(uno.find("a", href="https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1"))
        self.assertFalse(dos.select('a[href^="/normas/"]'))
        self.assertEqual(dos.select_one(".inv-titulo a")["href"],
                         "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-2")
        self.assertIn("30/11/2026", uno.get_text())
        self.assertIn("BOE-A-2026-1", uno.get_text())
        self.assertIn(RD, uno.get_text())
        for t in s.select("table"):
            for fila in t.select("tr"):
                self.assertLessEqual(len(fila.find_all(["th", "td"])), 4)
        self.assertEqual(s.select_one("#reales-decretos-leyes").get_text(), "Reales decretos-leyes (1)")
        self.assertEqual(s.select_one("#reales-decretos").get_text(), "Reales decretos (1)")

    def test_escapa_titulos(self):
        _, s = self.generar([dia("2026-12-01", (1, RD + " <script>alert(1)</script>"))])
        self.assertFalse(s.select(".inv-pagina script"))
        self.assertIn("<script>alert(1)</script>", s.select_one(".inv-titulo").get_text())

    def test_pagina_vacia(self):
        entradas, s = self.generar([])
        self.assertEqual(len(entradas), 1)
        self.assertIn("No hay reales decretos ni reales decretos-leyes", s.select_one(".inv-vacio").get_text())
        self.assertFalse(s.select("table"))

    def test_cronologia_y_estados(self):
        _, s = self.generar()
        self.assertIn("23 de diciembre de 2026. Se constituyeron las Cortes de la XVI Legislatura.",
                      s.select_one(".inv-hitos").get_text())
        self.assertIn("Sin candidato propuesto oficialmente todavía", s.select_one(".inv-estado").get_text())
        _, s = self.generar(valor="disueltas")
        self.assertNotIn("Se constituyeron", s.select_one(".inv-hitos").get_text())
        _, s = self.generar(valor="ordinaria")
        self.assertNotIn("Sin candidato propuesto", s.select_one(".inv-pagina").get_text())
        self.assertNotIn("el Gobierno cesante continúa en funciones hasta",
                         s.select_one("#gobierno-funciones").find("p").get_text())
        hito = ("2026-12-28", "Hito ficticio.", "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-99", "Fuente ficticia")
        with mock.patch.object(leg, "HITOS_INVESTIDURA", (hito,)):
            _, s = self.generar(valor="investidura")
            self.assertIn("Hito ficticio.", s.select_one(".inv-hitos").get_text())

    def test_sin_palabra_prohibida_ni_tarjetas(self):
        _, s = self.generar()
        c = s.select_one(".inv-pagina")
        self.assertNotRegex(c.get_text(), r"(?i)bolet[ií]n")
        self.assertFalse(c.select(".card, .tarjeta, [class*=card]"))
        self.assertFalse(c.select("u"))


class Integracion(unittest.TestCase):
    def test_css_sin_subrayados(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertIn("a,a:link,a:visited,a:hover,a:focus,a:focus-visible,a:active{text-decoration:none !important}", css)

    def test_enlaces_portada_y_diputados(self):
        for e in ("constituidas", "investidura", "ordinaria"):
            s = BeautifulSoup(leg.bloque_portada(e), "html.parser")
            self.assertIsNotNone(s.select_one('.leg-portada a[href="/investidura/"]'))
        src = (RAIZ / "build.py").read_text(encoding="utf-8")
        inicio = src.index("def renderizar_diputados(")
        fin = src.index("\ndef ", inicio + 10)
        self.assertIn("legislatura.ENLACE_INVESTIDURA", src[inicio:fin])
        self.assertIn('href="/investidura/"', leg.ENLACE_INVESTIDURA)
        self.assertIn("extras += renderizar_investidura(todos)", src)
        self.assertLess(src.index("    renderizar_normas(a_pintar, todos=todos)\n"),
                        src.index("extras += renderizar_investidura(todos)"))

    def test_wrapper_build(self):
        with tempfile.TemporaryDirectory() as t:
            raiz = pathlib.Path(t)
            capturado = {}

            def pagina(plantilla, carpeta, nombre, frag):
                capturado.update(frag)

            with mock.patch.object(build, "ROOT", raiz), \
                 mock.patch.object(build, "DATA_DIR", raiz / "data"), \
                 mock.patch.object(build, "NORMAS_DIR", raiz / "normas"), \
                 mock.patch.object(build, "_pagina_suelta", pagina):
                out = build.renderizar_investidura([dia("2026-11-30", (1, RD))])
            self.assertEqual(out[0]["url"], build.SITE_URL + "investidura/")
            self.assertIn("BOE-A-2026-1", capturado["CUERPO"])

    def test_valido_hasta(self):
        claves = {
            "investidura-sin-candidato": ("disueltas", "constituidas"),
            "investidura-en-periodo": ("investidura",),
            "investidura-gobierno-en-funciones": ("disueltas", "constituidas", "investidura"),
        }
        frases = {f.clave: f for f in leg.FRASES_TEMPORALES}
        v = verificador()
        for clave, estados in claves.items():
            f = frases[clave]
            self.assertEqual(f.valido_hasta, dt.date(2027, 1, 31))
            self.assertEqual(f.estados, estados)
            for e in estados:
                self.assertNotIn(clave, [x.clave for x in leg.frases_caducadas(dt.date(2027, 1, 31), e)])
                self.assertIn(clave, [x.clave for x in leg.frases_caducadas(dt.date(2027, 2, 1), e)])
        with mock.patch.object(leg, "ESTADO_LEGISLATURA", "constituidas"):
            # El verificador recarga legislatura; comprobar el resultado con la fecha fija.
            graves = v.comprobar_legislatura(RAIZ, dt.date(2027, 2, 1))
            self.assertTrue(any("investidura-sin-candidato" in x["detalle"] and x["nivel"] == v.GRAVE
                                for x in graves))
            vigentes = v.comprobar_legislatura(RAIZ, dt.date(2027, 1, 31))
            self.assertFalse(any("investidura-" in x["detalle"] for x in vigentes))


if __name__ == "__main__":
    unittest.main()
