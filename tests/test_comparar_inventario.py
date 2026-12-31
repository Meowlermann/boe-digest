"""Inventario del rediseño y comparación con la línea base (tools/comparar_inventario.py)."""
import json
import pathlib
import sys
import tempfile
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import comparar_inventario as ci  # noqa: E402


def pagina(title="Título", canonical="https://terceracamara.es/x.html", desc="Desc",
           tipos=("WebPage",), enlaces=(), robots=None, base=None):
    ld = json.dumps({"@context": "https://schema.org", "@graph": [{"@type": t} for t in tipos]})
    html = ["<html><head>"]
    if base:
        html.append(f'<base href="{base}">')
    html.append(f"<title>{title}</title>")
    if canonical is not None:
        html.append(f'<link rel="canonical" href="{canonical}">')
    if desc is not None:
        html.append(f'<meta name="description" content="{desc}">')
    if robots:
        html.append(f'<meta name="robots" content="{robots}">')
    html.append(f'<script type="application/ld+json">{ld}</script></head><body>')
    for h in enlaces:
        html.append(f'<a href="{h}">e</a>')
    html.append('<a name="sin-href">ancla</a></body></html>')
    return "".join(html)


def sitemap(urls):
    cuerpo = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    return f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{cuerpo}</urlset>'


class SitioBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sitio = pathlib.Path(self.tmp.name)
        self.escribir("index.html", pagina("Portada", "https://terceracamara.es/",
                                          enlaces=["/normas/", "/x.html", "https://www.boe.es/", "#a",
                                                   "mailto:contacto@terceracamara.es", "relativa.html"]))
        (self.sitio / "normas").mkdir()
        self.escribir("normas/index.html", pagina("Normas", "https://terceracamara.es/normas/", enlaces=["/"]))
        self.escribir("x.html", pagina("X", enlaces=["/"]))
        self.escribir("oculta.html", pagina("Oculta", "https://terceracamara.es/oculta.html", robots="noindex"))
        (self.sitio / "sitemap.xml").write_text(
            '<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<sitemap><loc>https://terceracamara.es/sitemap-otros.xml</loc></sitemap></sitemapindex>",
            encoding="utf-8")
        (self.sitio / "sitemap-otros.xml").write_text(sitemap([
            "https://terceracamara.es/", "https://terceracamara.es/normas/", "https://terceracamara.es/x.html"]),
            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def escribir(self, rel, texto):
        (self.sitio / rel).write_text(texto, encoding="utf-8")

    def inventario(self):
        return ci.generar_inventario(self.sitio)


class Inventario(SitioBase):
    def test_rutas_familias_y_campos(self):
        inv = self.inventario()
        paginas = {p["ruta"]: p for p in inv["paginas"]}
        self.assertEqual(sorted(paginas), ["/", "/normas/", "/oculta.html", "/x.html"])
        self.assertEqual(paginas["/"]["familia"], "portada")
        self.assertEqual(paginas["/normas/"]["familia"], "normas")
        self.assertEqual(paginas["/x.html"]["familia"], "raiz")
        self.assertEqual(paginas["/x.html"]["title"], "X")
        self.assertEqual(paginas["/x.html"]["canonical"], "https://terceracamara.es/x.html")
        self.assertEqual(paginas["/"]["jsonld"], ["WebPage"])
        self.assertTrue(paginas["/oculta.html"]["noindex"])
        self.assertEqual(paginas["/"]["sitemaps"], ["sitemap-otros.xml"])
        self.assertEqual(paginas["/oculta.html"]["sitemaps"], [])

    def test_enlaces_internos(self):
        inv = self.inventario()
        paginas = {p["ruta"]: p for p in inv["paginas"]}
        # /normas/, /x.html, #a y relativa.html son internos; BOE y mailto no.
        self.assertEqual(paginas["/"]["enlaces_internos"], 4)
        self.assertEqual(inv["totales"]["enlaces_internos"], 6)

    def test_sitemaps(self):
        inv = self.inventario()
        self.assertEqual(inv["sitemaps"], [
            {"fichero": "sitemap-otros.xml", "tipo": "urls", "urls": 3},
            {"fichero": "sitemap.xml", "tipo": "indice", "urls": 1},
        ])
        self.assertEqual(inv["totales"]["urls_en_sitemaps"], 3)
        self.assertEqual(inv["totales"]["urls_distintas_en_sitemaps"], 3)

    def test_csv_ida_y_vuelta(self):
        inv = self.inventario()
        salida = self.sitio / "inv.csv"
        self.assertEqual(len(ci.escribir_inventario(inv, salida)), 2)
        self.assertEqual(ci.leer_inventario(salida), inv)
        self.assertEqual(salida.read_text(encoding="utf-8"), ci.volcar_csv(inv))

    def test_determinista(self):
        self.assertEqual(ci.volcar(self.inventario()), ci.volcar(self.inventario()))

    def test_jsonld_invalido_y_tipos_en_lista(self):
        self.assertEqual(ci.tipos_jsonld(["{no"]), ["(JSON-LD no válido)"])
        self.assertEqual(ci.tipos_jsonld(['{"@type": ["A", "B"]}']), ["A", "B"])


class Comparacion(SitioBase):
    def comparar(self, justificados=(), estricto=False):
        base = getattr(self, "base", None)
        if base is None:
            base = self.base = self.inventario()
        return ci.comparar(base, self.inventario(), list(justificados), estricto=estricto)

    def test_igual_pasa(self):
        self.base = self.inventario()
        self.assertEqual(self.comparar()["fallos"], [])

    def test_ruta_perdida_falla(self):
        self.base = self.inventario()
        (self.sitio / "x.html").unlink()
        fallos = self.comparar()["fallos"]
        self.assertEqual([(f["ruta"], f["campo"]) for f in fallos], [("/x.html", "ruta")])

    def test_title_cambiado_falla(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("Otro", enlaces=["/"]))
        self.assertEqual([f["campo"] for f in self.comparar()["fallos"]], ["title"])

    def test_title_perdido_falla(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("", enlaces=["/"]).replace("<title></title>", ""))
        self.assertEqual([f["campo"] for f in self.comparar()["fallos"]], ["title"])

    def test_canonical_cambiado_falla(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("X", "https://terceracamara.es/y.html", enlaces=["/"]))
        self.assertEqual([f["campo"] for f in self.comparar()["fallos"]], ["canonical"])

    def test_sale_del_sitemap_falla(self):
        self.base = self.inventario()
        (self.sitio / "sitemap-otros.xml").write_text(
            sitemap(["https://terceracamara.es/", "https://terceracamara.es/normas/"]), encoding="utf-8")
        self.assertEqual([f["campo"] for f in self.comparar()["fallos"]], ["sitemap"])

    def test_pasa_a_noindex_falla(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("X", enlaces=["/"], robots="noindex, follow"))
        self.assertEqual([f["campo"] for f in self.comparar()["fallos"]], ["noindex"])

    def test_justificado_con_motivo_pasa(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("Otro", enlaces=["/"]))
        just = [{"ruta": "/x.html", "campo": "title", "motivo": "Cambio aprobado"}]
        res = self.comparar(just)
        self.assertEqual(res["fallos"], [])
        self.assertEqual(len(res["justificados"]), 1)

    def test_justificado_solo_vale_para_el_valor_indicado(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("Otro", enlaces=["/"]))
        just = [{"ruta": "/x.html", "campo": "title", "motivo": "Cambio aprobado", "despues": "Previsto"}]
        self.assertEqual(len(self.comparar(just)["fallos"]), 1)

    def test_ruta_nueva_y_description_son_avisos(self):
        self.base = self.inventario()
        self.escribir("nueva.html", pagina("Nueva", "https://terceracamara.es/nueva.html"))
        self.escribir("x.html", pagina("X", desc="Otra", enlaces=["/"]))
        res = self.comparar()
        self.assertEqual(res["fallos"], [])
        self.assertEqual(res["nuevas"], ["/nueva.html"])
        self.assertTrue(any("description" in a for a in res["avisos"]))

    def test_enlaces_solo_fallan_en_estricto(self):
        self.base = self.inventario()
        self.escribir("x.html", pagina("X"))
        self.assertEqual(self.comparar()["fallos"], [])
        self.assertTrue(self.comparar(estricto=True)["fallos"])

    def test_justificados_exigen_motivo(self):
        f = self.sitio / "j.json"
        f.write_text(json.dumps({"cambios": [{"ruta": "/x.html", "campo": "title"}]}), encoding="utf-8")
        with self.assertRaises(SystemExit):
            ci.cargar_justificados(f)

    def test_registra_commits_de_origen(self):
        base = self.sitio / "base.csv"
        datos = "a" * 40
        codigo = "b" * 40
        self.assertEqual(ci.main(["generar", "--sitio", str(self.sitio), "--salida", str(base),
                                  "--datos-commit", datos, "--codigo-commit", codigo]), 0)
        inv = ci.leer_inventario(base)
        self.assertEqual(inv["origen"], {"datos_commit": datos, "codigo_commit": codigo})
        self.assertEqual(ci.comparar(inv, self.inventario(), [])["fallos"], [])
        with self.assertRaises(SystemExit):
            ci.main(["generar", "--sitio", str(self.sitio), "--salida", str(self.sitio / "otro.csv"),
                     "--datos-commit", "no-es-un-sha"])

    def test_linea_de_ordenes_csv(self):
        base = self.sitio / "base.csv"
        self.assertEqual(ci.main(["generar", "--sitio", str(self.sitio), "--salida", str(base)]), 0)
        just = self.sitio / "j.json"
        just.write_text('{"cambios": []}', encoding="utf-8")
        args = ["comparar", "--sitio", str(self.sitio), "--base", str(base), "--justificados", str(just)]
        self.assertEqual(ci.main(args), 0)
        self.escribir("x.html", pagina("Cambiado", enlaces=["/"]))
        self.assertEqual(ci.main(args), 1)

    def test_linea_de_ordenes(self):
        base = self.sitio / "base.json"
        self.assertEqual(ci.main(["generar", "--sitio", str(self.sitio), "--salida", str(base)]), 0)
        just = self.sitio / "j.json"
        just.write_text('{"cambios": []}', encoding="utf-8")
        args = ["comparar", "--sitio", str(self.sitio), "--base", str(base), "--justificados", str(just)]
        self.assertEqual(ci.main(args), 0)
        (self.sitio / "x.html").unlink()
        self.assertEqual(ci.main(args), 1)


if __name__ == "__main__":
    unittest.main()
