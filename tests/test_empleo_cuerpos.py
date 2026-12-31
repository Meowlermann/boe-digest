"""Páginas por oposición: fuentes, sin plazos calculados y enlaces."""

import copy
import html as html_lib
import json
import pathlib
import re
import tempfile
import unittest

import empleo_cuerpos

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestCurated(unittest.TestCase):
    def setUp(self):
        self.datos = empleo_cuerpos.cargar()

    def test_tres_cuerpos_pedidos(self):
        self.assertEqual(
            [c["slug"] for c in self.datos["cuerpos"]],
            ["policia-nacional", "guardia-civil", "agentes-hacienda-publica"],
        )

    def test_cada_cifra_curada_tiene_fuente_boe(self):
        for c in self.datos["cuerpos"]:
            for p in c["plazas"]:
                self.assertRegex(p["fuente"], r"^BOE-A-\d{4}-\d+$", p["etiqueta"])
                self.assertTrue(p["donde"])
            for grupo in ("requisitos", "que_es"):
                for item in c[grupo]:
                    self.assertRegex(item["fuente"], r"^BOE-A-\d{4}-\d+$")

    def test_no_se_calculan_fechas(self):
        fuente = (ROOT / "empleo_cuerpos.py").read_text(encoding="utf-8")
        for prohibido in ("timedelta", "date.today", "import datetime", "plazo_literal", "dias_restantes"):
            self.assertNotIn(prohibido, fuente)
        curated = (ROOT / "curated" / "empleo_cuerpos.json").read_text(encoding="utf-8")
        self.assertNotRegex(curated, r"(?i)bolet[ií]n")
        self.assertNotRegex(fuente, r"(?i)bolet[ií]n")


class TestPaginas(unittest.TestCase):
    def test_paginas_generadas_si_existen(self):
        faltan = [s for s in empleo_cuerpos.rutas() if not (ROOT / s / "index.html").exists()]
        if faltan:
            self.skipTest("sitio no generado: " + ", ".join(faltan))
        for ruta in empleo_cuerpos.rutas():
            html = (ROOT / ruta / "index.html").read_text(encoding="utf-8")
            self.assertIn(f'rel="canonical" href="https://terceracamara.es/{ruta}"', html)
            self.assertIn('content="index, follow"', html)
            cuerpo = html.split('class="em-cuerpo"', 1)[1].split("Fuente: disposiciones", 1)[0]
            # Toda cifra visible del contenido propio lleva data-fuente BOE.
            sin_marcas = re.sub(r'<span class="em-cifra" data-fuente="BOE-A-\d{4}-\d+">.*?</span>', "", cuerpo)
            sin_marcas = re.sub(r"BOE-A-\d{4}-\d+", "", sin_marcas)
            sin_marcas = sin_marcas.replace("En 10 segundos", " ")
            sin_marcas = re.sub(r"<[^>]+>", " ", sin_marcas)
            # Años de normas y fechas de publicación no son cifras de plazas o sueldo.
            sin_marcas = re.sub(r"\b\d{1,2} de [a-záéíóú]+ de \d{4}", " ", sin_marcas, flags=re.I)
            sin_marcas = re.sub(r"\b\d+(?:/\d+){2,}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+/\d{4}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+/\d+\b", " ", sin_marcas)
            sin_marcas = re.sub(r"(?i)art[ií]culo\s+\d+", " ", sin_marcas)
            sin_marcas = re.sub(r"(?i)bases?\s+[\d.]+", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+(?:\.\d+)+\.?\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b(?:19|20)\d{2}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\bA2\b", " ", sin_marcas)
            sin_marcas = re.sub(r"(?i)apartado\s+\d+", " ", sin_marcas)
            sin_marcas = re.sub(r"\bC1\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b1 de enero\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d+(?:/\d+){2,}\b", " ", sin_marcas)
            sin_marcas = re.sub(r"\b\d{1,2} de [a-záéíóú]+", " ", sin_marcas, flags=re.I)
            sobran = re.findall(r"\d[\d.]*(?:,\d+)?", sin_marcas)
            self.assertEqual(sobran, [], ruta)

    def test_sitemap_y_hub(self):
        sm = ROOT / "sitemap-prioritario.xml"
        hub = ROOT / "empleo" / "index.html"
        if not sm.exists() or not hub.exists():
            self.skipTest("sitio no generado")
        texto = sm.read_text(encoding="utf-8")
        hub_txt = hub.read_text(encoding="utf-8")
        for ruta in empleo_cuerpos.rutas():
            self.assertIn(f"https://terceracamara.es/{ruta}", texto)
            slug = ruta.split("/")[1]
            self.assertIn(f'href="{slug}/"', hub_txt)


TITULOS_NUEVOS = {
    "policia-nacional": "Resolución de 4 de enero de 2027, de la Dirección General de la Policía, por la que se convoca oposición libre para ingreso en la Escala Básica del Cuerpo Nacional de Policía.",
    "guardia-civil": "Resolución 160/38001/2027, de 4 de enero, de la Dirección General de la Guardia Civil, por la que se convocan pruebas selectivas para ingreso en la Escala de Cabos y Guardias del Cuerpo de la Guardia Civil.",
    "agentes-hacienda-publica": "Resolución de 4 de enero de 2027, de la Presidencia de la Agencia Estatal de Administración Tributaria, por la que se convocan procesos selectivos para ingreso en el Cuerpo General Administrativo de la Administración del Estado, especialidad de Agentes de la Hacienda Pública.",
}
ULTIMAS_2026 = {
    "policia-nacional": "BOE-A-2026-15055",
    "guardia-civil": "BOE-A-2026-9982",
    "agentes-hacienda-publica": "BOE-A-2026-26950",
}


class TestLineaAnual(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.paginas = {}

    def pintar(self, hoy, regs=()):
        esc = lambda s: html_lib.escape(str(s), quote=True)

        def guardar(_pl, carpeta, nombre, frag):
            self.paginas[pathlib.Path(carpeta).name] = frag

        h = {"esc_html": esc, "esc_attr": esc, "fmt_date_es": lambda s: s,
             "jsonld_script": lambda o: json.dumps(o, ensure_ascii=False),
             "pagina_suelta": guardar, "plantilla": "", "site_url": "https://terceracamara.es/",
             "carpeta": pathlib.Path(self.tmp.name), "hoy": hoy}
        empleo_cuerpos.generar(h, list(regs))
        return self.paginas

    def linea(self, frag):
        m = re.search(r'<p class="em-cuerpo-anual">(.*?)</p>', frag["CUERPO"], re.S)
        self.assertIsNotNone(m)
        return m.group(1)

    def texto(self, s):
        return html_lib.unescape(re.sub(r"<[^>]+>", "", s))

    def test_con_convocatoria_del_ano(self):
        paginas = self.pintar("2026-12-31")
        for slug, ident in ULTIMAS_2026.items():
            with self.subTest(slug=slug):
                linea = self.linea(paginas[slug])
                self.assertEqual(self.texto(linea), f"Convocatoria 2026: publicada en el BOE ({ident}).")
                self.assertIn(f'href="https://www.boe.es/diario_boe/txt.php?id={ident}"', linea)
                self.assertLess(paginas[slug]["CUERPO"].index("em-cuerpo-anual"),
                                paginas[slug]["CUERPO"].index("em-c-que"))

    def test_sin_convocatoria_del_ano(self):
        # Una lista posterior no es una convocatoria nueva.
        lista = [{"id": "BOE-A-2027-10", "fecha": "2027-02-01", "tipo": "convocatoria",
                  "titulo": "Resolución de 30 de enero de 2027, de la Guardia Civil, por la que se publica la relación de aspirantes propuestos/as para ingresar."}]
        correccion = [{"id": "BOE-A-2027-11", "fecha": "2027-02-02", "tipo": "convocatoria",
                       "titulo": "Corrección de errores de la Resolución de la Dirección General de la Policía por la que se convoca oposición para ingreso en la Policía Nacional."}]
        paginas = self.pintar("2027-02-03", lista + correccion)
        for slug, ident in ULTIMAS_2026.items():
            with self.subTest(slug=slug):
                linea = self.linea(paginas[slug])
                self.assertEqual(self.texto(linea),
                                 f"Convocatoria 2027: aún no publicada en el BOE. La última es la de 2026 ({ident}).")
                self.assertIn(f'href="https://www.boe.es/diario_boe/txt.php?id={ident}"', linea)

    def test_cambia_sola_cuando_aparece_la_convocatoria(self):
        nuevos = [{"id": f"BOE-A-2027-{100 + i}", "fecha": "2027-01-05", "tipo": "convocatoria",
                   "titulo": TITULOS_NUEVOS[slug]}
                  for i, slug in enumerate(TITULOS_NUEVOS)]
        self.pintar("2027-01-03")
        paginas = self.pintar("2027-01-06", nuevos)
        for i, slug in enumerate(TITULOS_NUEVOS):
            with self.subTest(slug=slug):
                ident = f"BOE-A-2027-{100 + i}"
                linea = self.linea(paginas[slug])
                self.assertEqual(self.texto(linea), f"Convocatoria 2027: publicada en el BOE ({ident}).")
                self.assertIn(f'txt.php?id={ident}', linea)

    def test_ano_de_la_fecha_o_del_titulo(self):
        c = copy.deepcopy(empleo_cuerpos.cargar()["cuerpos"][1])
        self.assertEqual(empleo_cuerpos.anio_convocatoria(
            {"fecha": "2027-01-02", "titulo": "Resolución de 20 de diciembre de 2026, por la que se convoca..."}), "2027")
        self.assertEqual(empleo_cuerpos.anio_convocatoria(
            {"fecha": "", "titulo": "Resolución de 7 de julio de 2026, de la Dirección General..."}), "2026")
        self.assertEqual(empleo_cuerpos.anio_convocatoria(
            {"fecha": "", "titulo": "Resolución 160/38243/2026, de 5 de mayo, de la Dirección General..."}), "2026")
        for p in c["publicaciones_curadas"]:
            p["fecha"] = ""
        linea = empleo_cuerpos.linea_anual(c, [], "2027", str, str)
        self.assertIn("Convocatoria 2027:", linea)
        self.assertIn("La última es la de 2026", linea)

    def test_usa_todo_el_estado_guardado(self):
        import empleo
        from test_empleo import h_prueba

        carpeta = pathlib.Path(self.tmp.name) / "empleo"
        h, _ = h_prueba(carpeta, hoy="2027-12-20")
        estado = {"version": 1, "dias": {}, "registros": {
            "BOE-A-2027-200": {"fecha": "2027-01-05", "tipo": "convocatoria", "dept": "MINISTERIO DEL INTERIOR",
                               "epi": "", "titulo": TITULOS_NUEVOS["policia-nacional"]}}}
        empleo.generar_paginas(h, estado)
        html = (carpeta / "policia-nacional" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Convocatoria 2027:</b> publicada en el BOE", html)
        self.assertIn("BOE-A-2027-200", html)

    def test_titulos_y_descripciones(self):
        paginas = self.pintar("2028-03-01")
        esperados = {
            "policia-nacional": "Oposiciones a Policía Nacional: requisitos, plazas y última convocatoria",
            "guardia-civil": "Oposiciones a Guardia Civil: requisitos, plazas y última convocatoria",
            "agentes-hacienda-publica": "Oposiciones a Agentes de la Hacienda Pública: requisitos, plazas y última convocatoria",
        }
        for slug, titulo in esperados.items():
            with self.subTest(slug=slug):
                f = paginas[slug]
                self.assertEqual(html_lib.unescape(f["TITLE"]), f"{titulo} | La Tercera Cámara")
                self.assertNotRegex(f["HEADLINE"], r"\b\d{4}\b")
                desc = html_lib.unescape(f["META_DESC"]).lower()
                self.assertIn("2028", desc)
                self.assertIn("según el boe", desc)
                self.assertIn("sueldo", desc)
                self.assertNotRegex(desc, r"alerta|avís|aviso|notific")
        fuente = (ROOT / "empleo_cuerpos.py").read_text(encoding="utf-8")
        self.assertNotIn("2027", fuente)


class TestRediseno(unittest.TestCase):
    def pintar(self, hoy, regs=()):
        paginas = {}
        esc = lambda s: html_lib.escape(str(s), quote=True)

        def guardar(_pl, carpeta, nombre, frag):
            paginas[pathlib.Path(carpeta).name] = frag

        h = {"esc_html": esc, "esc_attr": esc, "fmt_date_es": lambda s: s,
             "jsonld_script": lambda o: json.dumps(o, ensure_ascii=False),
             "pagina_suelta": guardar, "plantilla": "", "site_url": "https://terceracamara.es/",
             "carpeta": pathlib.Path("/tmp"), "hoy": hoy}
        empleo_cuerpos.generar(h, list(regs))
        return paginas

    def test_resumen_y_orden(self):
        paginas = self.pintar("2026-12-31")
        for slug, frag in paginas.items():
            cuerpo = frag["CUERPO"]
            with self.subTest(slug=slug):
                self.assertIn("En 10 segundos", cuerpo)
                self.assertLess(cuerpo.index("em-cuerpo-resumen"), cuerpo.index('id="em-c-plazas"'))
                self.assertLess(cuerpo.index('id="em-c-plazas"'), cuerpo.index('id="em-c-req"'))
                for ancla in ("#em-c-plazas", "#em-c-req", "#em-c-sueldo", "#em-c-pub"):
                    self.assertIn(f'href="{ancla}"', cuerpo)
                self.assertIn("Ver la convocatoria en el BOE", cuerpo)
                self.assertNotIn("el sitio", cuerpo.lower())
                self.assertNotIn("según la base", cuerpo.lower())
                self.assertIn("19.734,76" if slug != "agentes-hacienda-publica" else "12.920,82", cuerpo)
                self.assertIn("Personal%20Funcionario%202027.pdf", cuerpo)
                self.assertNotIn('<ul class="em-cuerpo-lista"><ul', cuerpo)

    def test_sueldo_policia_y_guardia(self):
        paginas = self.pintar("2026-12-31")
        for slug in ("policia-nacional", "guardia-civil"):
            cuerpo = paginas[slug]["CUERPO"]
            with self.subTest(slug=slug):
                for cifra in ("941,16", "12.920,82", "486,71", "6.813,94", "19.734,76"):
                    self.assertIn(cifra, cuerpo)
                self.assertIn("Otros pagos no incluidos", cuerpo)
                self.assertIn("academia", cuerpo.lower())
                self.assertNotIn("sueldo completo</", cuerpo)

    def test_areas_tactiles_en_css(self):
        css = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertIn("min-height:44px", css.replace(" ", ""))
        self.assertIn(".em-cuerpo-saltos a", css)
        self.assertIn("nav.miga a", css)


    def test_sueldo_mismo_criterio_y_avisos(self):
        for hoy in ("2026-12-31", "2027-01-01"):
            paginas = self.pintar(hoy)
            trabajos = []
            for slug, frag in paginas.items():
                cuerpo = frag["CUERPO"]
                with self.subTest(hoy=hoy, slug=slug):
                    resumen = cuerpo.split('<section class="em-cuerpo-resumen"', 1)[1].split("</section>", 1)[0]
                    sueldo = cuerpo.split('id="em-c-sueldo"', 1)[1].split("</section>", 1)[0]
                    destacado = resumen.split('class="cifra cifra-sueldo"', 1)[1].split('class="cifra-aviso"', 1)[0]
                    self.assertIn("al año: sueldo base y complemento de destino", destacado)
                    self.assertNotIn("12.920,82", destacado)
                    aviso = re.search(r'<li class="cifra-aviso">(.*?)</li>', resumen).group(1)
                    self.assertLess(sueldo.index(aviso), sueldo.index('<dl class="em-sueldos-dl'))
                    self.assertNotIn("ni el general ni el singular", sueldo)
                    if slug == "agentes-hacienda-publica":
                        self.assertIn("19.324,84", destacado)
                        self.assertIn("22.250,84", destacado)
                        self.assertIn("el nivel depende del puesto", destacado)
                        self.assertIn("el sueldo total incluye más conceptos", aviso)
                        self.assertNotIn("es mayor", aviso)
                        self.assertIn("comprobar declaraciones", cuerpo)
                        self.assertIn("BOE-A-2023-25758", sueldo)
                    else:
                        self.assertIn("19.734,76", destacado)
                        self.assertIn("el sueldo real es mayor", aviso)
                        self.assertIn("Ley Orgánica 2/1986, artículo 11", cuerpo)
                        self.assertIn("Ley Orgánica 2/1986, artículo 12", cuerpo)
                    trabajos.append(re.search(r'<p class="em-cuerpo-trabajo">(.*?)</p>', resumen).group(1))
            self.assertEqual(len(set(trabajos)), 3)

    def test_importes_no_separan_el_euro(self):
        css = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
        self.assertIn(".em-importe{white-space:nowrap}", css)
        for frag in self.pintar("2026-12-31").values():
            importes = re.findall(r'<span class="em-importe">(.*?)</span></span>', frag["CUERPO"])
            self.assertTrue(importes)
            for importe in importes:
                self.assertTrue(importe.endswith("&nbsp;€"), importe)


if __name__ == "__main__":
    unittest.main()
