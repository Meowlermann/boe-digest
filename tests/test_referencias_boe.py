"""Historial de normas desde el análisis oficial del BOE. Sin red."""
import copy
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))
import build  # noqa: E402
import referencias_boe as rb  # noqa: E402
import robots_boe  # noqa: E402
import backfill_referencias_boe as bf  # noqa: E402

FIX = RAIZ / "tests" / "referencias_boe"
A = "BOE-A-2026-24700"
B = "BOE-A-2026-27039"
C = "BOE-A-2026-26373"


def fixture(ref):
    return (FIX / f"{ref}.html").read_bytes()


def refs(ref):
    r = rb.extraer(fixture(ref), ref)
    # Las materias van aparte (story["materias_boe"]); las referencias guardadas
    # solo llevan anteriores y posteriores.
    r.pop("materias", None)
    return r


def ediciones(con_referencias=True):
    dias = json.loads((FIX / "ediciones.json").read_text(encoding="utf-8"))
    if con_referencias:
        for d in dias:
            for s in d["boe"]["stories"]:
                s["referencias"] = refs(s["ref"])
    return dias


class Respuesta:
    def __init__(self, status=200, content=b"", headers=None):
        self.status_code = status
        self.content = content if isinstance(content, bytes) else content.encode("utf-8")
        self.text = self.content.decode("utf-8")
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.data = self.root / "data"
        self.normas = self.root / "normas"
        self.data.mkdir()
        self.normas.mkdir()
        self.robots = (robots_boe._reglas, robots_boe.origen)
        robots_boe.cargar("User-agent: *\nDisallow: /diario_boe/xml.php?\n", "prueba")
        self.patches = [
            mock.patch.object(build, "DATA_DIR", self.data),
            mock.patch.object(build, "NORMAS_DIR", self.normas),
            mock.patch("requests.sessions.Session.request", side_effect=AssertionError("red prohibida en tests")),
            mock.patch.object(build, "_REFERENCIAS_LEIDAS", {}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        robots_boe._reglas, robots_boe.origen = self.robots
        self.tmp.cleanup()

    def guardar(self, dias):
        for d in dias:
            (self.data / f"{d['id']}.json").write_text(
                json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    def leer(self):
        return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(self.data.glob("*.json"))]

    def pintar(self, dias):
        with mock.patch.object(build, "_indice_normas", lambda *a, **k: None):
            build.renderizar_normas(dias)
        return {p.stem: p.read_text(encoding="utf-8") for p in self.normas.glob("BOE-*.html")}


class Extraccion(Base):
    def test_xml_diario_anteriores_y_posteriores(self):
        # Estructura del XML diario; contenido tomado de las páginas oficiales.
        x = rb.extraer_xml(f"""<documento><metadatos><identificador>{A}</identificador></metadatos>
        <analisis><referencias>
        <anteriores><anterior referencia="BOE-A-2015-11724" orden="">
          <palabra codigo="1">  MODIFICA  </palabra>
          <texto> el art. 177   del texto refundido </texto></anterior></anteriores>
        <posteriores><posterior referencia="{B}" orden="">
          <palabra codigo="301"> SE PUBLICA  Acuerdo de\n convalidación </palabra>
          <texto>, por Resolución  de 22 de diciembre de 2026</texto></posterior></posteriores>
        </referencias></analisis></documento>""")
        self.assertEqual(x["anteriores"], [{"referencia": "BOE-A-2015-11724", "palabra": "MODIFICA",
                                           "texto": "el art. 177 del texto refundido"}])
        self.assertEqual(x["posteriores"], [{"referencia": B, "palabra": "SE PUBLICA Acuerdo de convalidación",
                                            "texto": ", por Resolución de 22 de diciembre de 2026"}])

    def test_xml_api_real(self):
        x = rb.extraer((FIX / f"{C}-api.xml").read_bytes(), C)
        self.assertEqual([e["palabra"] for e in x["anteriores"]],
                         ["PRORROGA", "DE CONFORMIDAD con", "DE CONFORMIDAD con"])
        self.assertEqual(x["posteriores"][0], {
            "referencia": "BOE-A-2026-27038", "palabra": "SE PUBLICA Acuerdo de convalidación",
            "texto": ", por Resolución de 22 de diciembre"})

    def test_html_real_y_espacios(self):
        a, b, c = refs(A), refs(B), refs(C)
        self.assertEqual(len(a["anteriores"]), 5)
        self.assertEqual([e["referencia"] for e in a["posteriores"]], [B])
        self.assertEqual(b["anteriores"][0]["palabra"], "PUBLICA Acuerdo de convalidación")
        self.assertEqual(b["posteriores"], [])
        self.assertEqual(len(c["posteriores"]), 1)  # las dos vistas del HTML no duplican
        self.assertEqual([e["referencia"] for e in c["anteriores"]],
                         ["BOE-A-2022-22128", "BOE-A-2003-21614", "BOE-A-1997-25336"])

    def test_documento_vacio_y_error(self):
        self.assertEqual(rb.extraer_xml("<documento><analisis/></documento>"), {**rb.vacias(), "materias": []})
        vacio = f"<html><head><title>{A} Título</title></head><body><div id='textoxslt'>Texto</div></body></html>"
        self.assertEqual(rb.extraer(vacio, A), {**rb.vacias(), "materias": []})
        with self.assertRaises(ValueError):
            rb.extraer("<html><title>Error</title><body>No disponible</body></html>", A)
        with self.assertRaises(ValueError):
            rb.extraer(fixture(B), A)
        with self.assertRaises(ValueError):
            rb.extraer("<response><status><code>404</code></status><data/></response>")

    def test_reutiliza_descarga_diaria(self):
        r = Respuesta(content=fixture(B).decode().replace("</body>", "<div id='textoxslt'><p>Texto oficial.</p></div></body>"))
        with mock.patch.object(build, "get", return_value=r) as get:
            self.assertEqual(build.texto_disposicion(B), "Texto oficial.")
            self.assertEqual(get.call_count, 1)
        dia = {"id": "2026-12-24", "boe": {"stories": [{"ref": B}]}}
        with mock.patch.object(rb.Descargador, "__call__", side_effect=AssertionError("descarga extra")):
            build.completar_referencias(dia)
        self.assertEqual(dia["boe"]["stories"][0]["referencias"], refs(B))

    def test_convalidacion_fuera_de_las_piezas_de_la_edicion(self):
        dias = ediciones(False)
        original = dias[0]["boe"]["stories"][0]
        dia = {"id": "2026-12-24", "boe": {"stories": []}}
        titulo = dias[2]["boe"]["stories"][0]["titulo_oficial"]
        with mock.patch.object(rb.Descargador, "__call__", return_value=refs(B)) as get:
            build.completar_referencias(dia, {"entradas": [{"ident": B, "titulo": titulo}]})
            self.assertEqual(get.call_count, 1)
        self.assertEqual(dia["boe"]["stories"], [])
        self.assertEqual(dia["boe"]["referencias_adicionales"][0]["ref"], B)
        rel = rb.relaciones(original, rb.indice([dias[0], dia]))
        self.assertEqual([x["referencia"] for x in rel["posteriores"]], [B])

    def test_fallo_diario_no_impide_guardar(self):
        dia = {"id": "2026-12-24", "boe": {"stories": [{"ref": B}]}}
        with mock.patch.object(rb.Descargador, "__call__", side_effect=RuntimeError("fallo")):
            build.completar_referencias(dia)
        self.assertNotIn("referencias", dia["boe"]["stories"][0])


class Render(Base):
    def test_cruce_inverso_y_deduplicacion(self):
        dias = ediciones()
        original = dias[0]["boe"]["stories"][0]
        original.pop("referencias")  # norma antigua, sin volver a descargarla
        idx = rb.indice(dias)
        rel = rb.relaciones(original, idx)
        self.assertEqual(len(rel["posteriores"]), 1)
        self.assertEqual(rel["posteriores"][0]["referencia"], B)

        original["referencias"] = refs(A)
        dias[2]["boe"]["stories"][0]["referencias"]["anteriores"][0]["palabra"] = "  publica   ACUERDO de convalidación "
        rel = rb.relaciones(original, rb.indice(dias))
        self.assertEqual(len(rel["posteriores"]), 1)
        self.assertEqual(rb.accion("SE PUBLICA  Acuerdo de convalidación"),
                         rb.accion("PUBLICA Acuerdo de convalidación"))

    def test_paginas_enlaces_y_citas(self):
        dias = ediciones()
        self.guardar(dias[1:])  # el cruce lee también ediciones fuera de la ventana
        paginas = self.pintar([dias[0]])
        self.assertIn(B, paginas[A])
        soup = BeautifulSoup(paginas[A], "html.parser")
        bloque = soup.select_one(".historial-boe")
        self.assertIsNotNone(bloque)
        # B no tiene ficha generada: solo BOE oficial.
        self.assertIsNone(bloque.find("a", href=f"/normas/{B}.html"))
        self.assertIsNotNone(bloque.find("a", href=f"https://www.boe.es/buscar/doc.php?id={B}"))

        paginas = self.pintar(dias)
        bloque = BeautifulSoup(paginas[A], "html.parser").select_one(".historial-boe")
        self.assertEqual(bloque.h2.get_text(), "Historial y relaciones en el BOE")
        self.assertEqual([h.get_text() for h in bloque.find_all("h3")],
                         ["Qué ha pasado después", "Qué modifica o afecta esta norma"])
        self.assertIsNotNone(bloque.find("a", href=f"/normas/{B}.html"))
        self.assertIsNotNone(bloque.find("a", href=f"https://www.boe.es/buscar/doc.php?id={B}"))
        self.assertIsNotNone(bloque.find("a", href="https://www.boe.es/buscar/doc.php?id=BOE-A-2015-11724"))
        self.assertIsNone(bloque.find("a", href="/normas/BOE-A-2015-11724.html"))
        detalles = bloque.find("details")
        self.assertIn("De conformidad con", detalles.get_text())
        detalles.decompose()
        self.assertNotIn("De conformidad con", bloque.get_text())
        self.assertEqual(len(bloque.find_all("a", href=f"/normas/{B}.html")), 1)
        self.assertNotIn("__SSR_", paginas[A])

        cb = BeautifulSoup(paginas[B], "html.parser").select_one(".historial-boe")
        self.assertEqual([h.get_text() for h in cb.find_all("h3")], ["Qué modifica o afecta esta norma"])
        self.assertIsNotNone(cb.find("a", href=f"/normas/{A}.html"))

    def test_sin_referencias_no_hay_bloque(self):
        dias = ediciones(False)
        dias[1]["boe"]["stories"][0]["referencias"] = rb.vacias()
        dias[2]["boe"]["stories"][0]["referencias"] = {
            "anteriores": [{"referencia": A, "palabra": "DE CONFORMIDAD con", "texto": "la ley"}],
            "posteriores": []}
        paginas = self.pintar(dias)
        self.assertEqual(len(paginas), 3)
        for p in paginas.values():
            self.assertNotIn("Historial y relaciones en el BOE", p)
            self.assertNotIn("__SSR_HISTORIAL__", p)

    def test_escapa_texto_y_descarta_identificadores_invalidos(self):
        s = {"ref": A, "referencias": {"anteriores": [
            {"referencia": C, "palabra": "MODIFICA", "texto": "<script>alert(1)</script>"},
            {"referencia": "javascript:alert(1)", "palabra": "DEROGA", "texto": "x"}],
            "posteriores": []}}
        out = rb.render(s, rb.indice([]), set())
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn("javascript:", out)

    def test_determinista(self):
        dias = ediciones()
        s = dias[0]["boe"]["stories"][0]
        self.assertEqual(rb.render(s, rb.indice(dias), {A, B}),
                         rb.render(s, rb.indice(list(reversed(dias))), {A, B}))


class Backfill(Base):
    def test_dry_run_sin_red_ni_escritura(self):
        self.guardar(ediciones(False))
        antes = {f.name: f.read_bytes() for f in self.data.iterdir()}
        with mock.patch.object(rb, "Descargador", side_effect=AssertionError("no debe descargar")):
            self.assertEqual(bf.main(["--data-dir", str(self.data), "--dry-run"]), 0)
        self.assertEqual(antes, {f.name: f.read_bytes() for f in self.data.iterdir()})

    def test_limite_idempotencia_y_solo_referencias(self):
        inicial = ediciones(False)
        self.guardar(inicial)
        llamadas = []

        def descargar(ref):
            llamadas.append(ref)
            return refs(ref)

        r1 = bf.ejecutar(self.data, limite=1, descargar=descargar, log=lambda *_: None)
        self.assertEqual(r1["completadas"], 1)
        self.assertEqual(llamadas, [B])  # de la edición más reciente a la más antigua
        r2 = bf.ejecutar(self.data, limite=10, descargar=descargar, log=lambda *_: None)
        self.assertEqual(r2["completadas"], 2)
        antes = {f.name: f.read_bytes() for f in self.data.iterdir()}
        r3 = bf.ejecutar(self.data, limite=10, descargar=descargar, log=lambda *_: None)
        self.assertEqual(r3["completadas"], 0)
        self.assertEqual(len(llamadas), 3)
        self.assertEqual(antes, {f.name: f.read_bytes() for f in self.data.iterdir()})
        final = self.leer()
        for d in final:
            for s in d["boe"]["stories"]:
                self.assertEqual(s.pop("referencias"), refs(s["ref"]))
        self.assertEqual(final, inicial)

    def test_errores_quedan_pendientes_y_bloqueo_detiene(self):
        self.guardar(ediciones(False))
        llamadas = []

        def descargar(ref):
            llamadas.append(ref)
            if ref == B:
                raise ValueError("ilegible")
            raise rb.Bloqueo("403")

        r = bf.ejecutar(self.data, limite=10, descargar=descargar, log=lambda *_: None)
        self.assertEqual(llamadas, [B, C])
        self.assertTrue(r["bloqueado"])
        self.assertEqual(r["errores"], 2)
        self.assertTrue(all("referencias" not in d["boe"]["stories"][0] for d in self.leer()))

    def test_respeta_robots_y_usa_html_permitido(self):
        sesion = mock.Mock()
        pedidas = []

        def get(url, **kw):
            pedidas.append(url)
            if url == robots_boe.URL_ROBOTS:
                return Respuesta(content="User-agent: *\nDisallow: /diario_boe/xml.php?\n")
            return Respuesta(content=fixture(B))

        sesion.get.side_effect = get
        pausas = []
        d = rb.Descargador(sesion=sesion, dormir=pausas.append, log=lambda *_: None)
        obtenido = d(B)
        self.assertEqual(obtenido.pop("materias", None), rb.materias_html(BeautifulSoup(fixture(B), "html.parser")))
        self.assertEqual(obtenido, refs(B))
        self.assertEqual(pedidas, [robots_boe.URL_ROBOTS, rb.URL_HTML.format(ident=B)])
        self.assertEqual(pausas, [rb.PAUSA])

    def test_usa_xml_si_robots_lo_permite(self):
        sesion = mock.Mock()
        pedidas = []

        def get(url, **kw):
            pedidas.append(url)
            if url == robots_boe.URL_ROBOTS:
                return Respuesta(content="User-agent: *\nAllow: /\n")
            return Respuesta(content=(FIX / f"{C}-api.xml").read_bytes())

        sesion.get.side_effect = get
        d = rb.Descargador(sesion=sesion, dormir=lambda *_: None, log=lambda *_: None)
        self.assertEqual(len(d(C)["posteriores"]), 1)
        self.assertEqual(pedidas[-1], rb.URL_XML.format(ident=C))

    def test_robots_excluye_ambas_fuentes_o_redirige(self):
        sesion = mock.Mock()
        sesion.get.return_value = Respuesta(content="User-agent: *\nDisallow: /\n")
        d = rb.Descargador(sesion=sesion, dormir=lambda *_: None, log=lambda *_: None)
        with self.assertRaises(ValueError):
            d(B)
        self.assertEqual(sesion.get.call_count, 1)

        sesion = mock.Mock()
        sesion.get.side_effect = [
            Respuesta(content="User-agent: *\nDisallow: /diario_boe/xml.php?\n"),
            Respuesta(status=302, headers={"Location": rb.URL_XML.format(ident=B)}),
        ]
        d = rb.Descargador(sesion=sesion, dormir=lambda *_: None, log=lambda *_: None)
        with self.assertRaises(ValueError):
            d(B)
        self.assertEqual(sesion.get.call_count, 2)

        sesion = mock.Mock()
        sesion.get.side_effect = [
            Respuesta(content="User-agent: *\nAllow: /\n"),
            Respuesta(status=429),
        ]
        d = rb.Descargador(sesion=sesion, dormir=lambda *_: None, log=lambda *_: None)
        with self.assertRaises(rb.Bloqueo):
            d(B)


if __name__ == "__main__":
    unittest.main()
