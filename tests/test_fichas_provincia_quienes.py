"""PR A (B1): «Los N diputados por X en la XV Legislatura», arriba de las
fichas /diputados/provincia-*.html. Cruce letra por letra con las listas del
29-N (regla de #109), dudosos sin marcar, línea de anclas, sin la subsección de
salientes ni el recuadro Diputados / Circunscripción. Fixtures ficticios."""
import html as html_mod
import json
import pathlib
import re
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))
import build  # noqa: E402
import elecciones as el  # noqa: E402
from test_elecciones import CANDIDATURAS, CORRECCION, RD, RD_ANT  # noqa: E402

CSS = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
FICHAS_PROV = sorted((RAIZ / "diputados").glob("provincia-*.html"))


def _f(nombre, circ, slug, **kw):
    return {"natural": nombre, "circunscripcion": circ, "slug": slug, "partido": "PSOE",
            "grupo": "", "intervenciones": 3, "votaciones": 10, "si": 4, "no": 3, "abstencion": 1, **kw}


class Cruce(unittest.TestCase):
    def setUp(self):
        self.d = el.construir(RD, CANDIDATURAS, CORRECCION, RD_ANT)
        self.fichas = [
            _f("Ana Uno Dos", "Huesca", "ana"),               # idéntico: titular n.º 1 en Huesca
            _f("Lola Trece", "Huesca", "lola"),               # idéntico: suplente en Ceuta
            _f("Eva María Seis", "Huesca", "eva"),            # un nombre de más: dudoso
            _f("Pepe Roca López", "Huesca", "pepe"),          # mismos apellidos: dudoso
            _f("Gil Ochos", "Huesca", "gil"),                 # una letra de más: dudoso
            _f("Zoe Ninguna Nada", "Huesca", "zoe"),          # sin nada parecido: no figura
        ]
        self.est = el.estado_listas(self.d, self.fichas)

    def test_tipos(self):
        self.assertEqual({k: v["tipo"] for k, v in self.est.items()},
                         {"ana": "lista", "lola": "lista", "eva": "dudoso", "pepe": "dudoso",
                          "gil": "dudoso", "zoe": "no"})

    def test_misma_regla_que_109(self):
        marcados = {s["ficha"]["slug"] for xs in el.cruzar_salientes(self.d, self.fichas).values() for s in xs}
        self.assertEqual(marcados, {k for k, v in self.est.items() if v["tipo"] == "lista"})

    def test_lineas(self):
        nc = {"Ceuta": "Ceuta", "Huesca": "Huesca"}.get
        self.assertEqual(el.linea_listas(self.est["ana"], "Huesca", nc),
                         "Va en la lista de PARTIDO SOCIALISTA OBRERO ESPAÑOL, n.º 1".replace(
                             "PARTIDO SOCIALISTA OBRERO ESPAÑOL", el._corto(self.est["ana"]["s"]["candidatura"])))
        self.assertEqual(el.linea_listas(self.est["lola"], "Huesca", nc),
                         "Va de suplente n.º 1 en la lista de PARTIDO POPULAR por Ceuta")
        for dudoso in ("eva", "pepe", "gil"):
            self.assertEqual(el.linea_listas(self.est[dudoso], "Huesca", nc), "")
        self.assertEqual(el.linea_listas(self.est["zoe"], "Huesca", nc),
                         "No figura con su nombre completo en las listas al Congreso del 29-N")

    def test_seccion(self):
        h = el.lista_dip_html(self.fichas, "Huesca", "Huesca", self.est, self.d, lambda g: "Grupo X",
                              lambda c: c, '<nav class="pd-anclas">A</nav>')
        self.assertIn('<h2 id="prov-diputados">Los 6 diputados por Huesca en la XV Legislatura</h2>', h)
        self.assertLess(h.index("pd-anclas"), h.index("pd-lista-dip"))
        self.assertEqual(re.findall(r'<li><a href="([^"]+)\.html">', h), [f["slug"] for f in self.fichas])
        self.assertEqual(h.count('class="pd-lista"'), 3)      # ana, lola, zoe; los dudosos sin línea
        self.assertIn("3 intervenciones · 8 votos emitidos de 10", h)
        self.assertIn(el.url_boe(el.ID_CANDIDATURAS), h)
        self.assertIn(el.url_boe(el.ID_CORRECCION), h)
        for prohibido in ("<table", "tarjeta", "rejilla"):
            self.assertNotIn(prohibido, h)

    def test_singular(self):
        uno = [_f("Kiko Doce", "Ceuta", "kiko")]
        h = el.lista_dip_html(uno, "Ceuta", "Ceuta", el.estado_listas(self.d, uno), self.d,
                              lambda g: "", lambda c: c)
        self.assertIn(">El diputado por Ceuta en la XV Legislatura</h2>", h)
        self.assertNotIn("Los 1 ", h)

    def test_sin_datos_electorales_no_hay_linea(self):
        h = el.lista_dip_html(self.fichas, "Huesca", "Huesca", {}, None, lambda g: "", lambda c: c)
        self.assertNotIn("pd-lista\"", h)
        self.assertNotIn("Listas del 29-N", h)

    def test_bloque_29n_sin_salientes(self):
        h = el.bloque_ficha(self.d, "Huesca", None, "Huesca", "huesca")
        self.assertNotIn("Diputados salientes en las listas", h)
        self.assertNotIn("elec-rep", h)

    def test_anclas_solo_de_lo_que_hay(self):
        cuerpo = '<h2 id="elec-29n"></h2><h2 id="prov-faq"></h2>'
        a = el.anclas_html(cuerpo)
        self.assertEqual(re.findall(r'href="#([^"]+)"', a), ["prov-diputados", "elec-29n", "prov-faq"])
        self.assertNotIn("tus-senadores", a)
        self.assertEqual(el.anclas_html(""), "")


class Plantilla(unittest.TestCase):
    def test_sin_recuadro(self):
        pl = build.plantilla_con_aviso(build.TEMPLATE_NORMA.read_text(encoding="utf-8"))
        self.assertIn('<dl class="ficha">', pl)
        sin = build.sin_recuadro_ficha(pl)
        self.assertNotIn('<dl class="ficha">', sin)
        self.assertIn(build.AVISO_LEGISLATURA, sin)


class Estilo(unittest.TestCase):
    def test_sin_subrayados_ni_tarjetas(self):
        css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
        reglas = [(s.strip(), c.replace(" ", "")) for s, c in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
                  if ".pd-" in s or ".prov-dip" in s]
        self.assertTrue(reglas)
        for sel, c in reglas:
            self.assertNotIn("underline", c, sel)
            self.assertNotIn("background", c, sel)
            self.assertNotIn("box-shadow", c, sel)
            m = re.search(r"text-decoration:([^;]+)", c)
            if m:
                self.assertEqual(m.group(1), "none", sel)
        todos = " ".join(s for s, _c in reglas)
        for e in (":visited", ":hover", ":focus", ":focus-visible", ":active"):
            self.assertIn(f".pd-lista-dip a{e}", todos)
            self.assertIn(f".pd-anclas a{e}", todos)
            self.assertIn(f".prov-dip .elec-nota a{e}", todos)


@unittest.skipUnless(len(FICHAS_PROV) == 52, "hace falta el render completo (52 fichas de provincia)")
class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paginas = {p.name: p.read_text(encoding="utf-8") for p in FICHAS_PROV}
        cls.datos = el.cargar()

    def test_lista_antes_de_elecciones_y_sin_lo_quitado(self):
        for n, h in self.paginas.items():
            self.assertIn('id="prov-diputados"', h, n)
            self.assertLess(h.index('id="prov-diputados"'), h.index('id="elec-29n"'), n)
            self.assertLess(h.index('class="entradilla"'), h.index('id="prov-diputados"'), n)
            self.assertNotIn('<dl class="ficha">', h, n)
            self.assertNotIn("Diputados salientes en las listas", h, n)
            self.assertNotIn("rejilla-dip", h, n)

    def test_anclas_validas(self):
        for n, h in self.paginas.items():
            nav = re.search(r'<nav class="pd-anclas"[^>]*>(.*?)</nav>', h, re.S)
            self.assertTrue(nav, n)
            anclas = re.findall(r'href="#([^"]+)"', nav.group(1))
            self.assertEqual(anclas[:2], ["prov-diputados", "elec-29n"], n)
            for a in anclas:
                self.assertIn(f'id="{a}"', h, f"{n}: #{a}")

    def test_h2_y_numero_como_itemlist(self):
        for n, h in self.paginas.items():
            item = next(x for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
                        if "ItemList" in x)
            lista = next(g for g in json.loads(item).get("@graph", [json.loads(item)])
                         if g.get("@type") == "ItemList")
            sec = re.search(r'<section class="prov-dip".*?</section>', h, re.S).group(0)
            slugs = re.findall(r'<li><a href="([^"]+)\.html">', sec)
            self.assertEqual(len(slugs), lista["numberOfItems"], n)
            self.assertEqual([u["url"].rsplit("/", 1)[1][:-5] for u in lista["itemListElement"]], slugs, n)
            h2 = re.search(r'<h2 id="prov-diputados">(.*?)</h2>', sec).group(1)
            if len(slugs) == 1:
                self.assertTrue(h2.startswith("El diputado por "), n)
            else:
                self.assertTrue(h2.startswith(f"Los {len(slugs)} diputados por "), n)
            self.assertTrue(h2.endswith(" en la XV Legislatura"), n)
        for n in ("provincia-ceuta.html", "provincia-melilla.html"):
            self.assertIn(">El diputado por ", self.paginas[n])

    def test_linea_coincide_con_elecciones_2026(self):
        """Cada «Va en la lista de…» apunta a un puesto del JSON cuyo nombre
        coincide letra por letra (clave de #109) con el de la ficha."""
        por_circ = {c["circunscripcion"]: c for c in self.datos["circunscripciones"]}
        vistos = 0
        for n, h in self.paginas.items():
            sec = re.search(r'<section class="prov-dip".*?</section>', h, re.S).group(0)
            for li in re.findall(r"<li>(.*?)</li>", sec, re.S):
                nombre = html_mod.unescape(re.search(r'\.html">([^<]+)</a>', li).group(1))
                m = re.search(r'<span class="pd-lista">(.*?)</span>', li)
                if not m or not m.group(1).startswith("Va "):
                    continue
                vistos += 1
                t = html_mod.unescape(m.group(1))
                r = (re.match(r"Va en la lista de (.+?)(?: por (?:.+))?, n\.º (\d+)$", t)
                     or re.match(r"Va de suplente n\.º (\d+) en la lista de (.+?)(?: por (.+))?$", t))
                self.assertTrue(r, t)
                clave = el.clave_cruce(nombre)
                encontrados = [
                    (c, k) for c in por_circ.values() for k in c["candidaturas"]
                    for lst in (k["titulares"], k["suplentes"]) for i, x in enumerate(lst)
                    if el.clave_cruce(x) == clave]
                self.assertEqual(len(encontrados), 1, nombre)
                c, k = encontrados[0]
                puesto = int(r.group(2) if t.startswith("Va en") else r.group(1))
                cc = el.circ_congreso(c["circunscripcion"])
                if f"provincia-{build._slug_txt(cc)}.html" == n:
                    self.assertNotIn(" por ", t.replace(el._corto(k), ""), nombre)
                else:                                  # se presenta por otra provincia
                    self.assertIn(f" por {build.nombre_circunscripcion(cc)}", t, nombre)
                lista = k["titulares"] if t.startswith("Va en") else k["suplentes"]
                self.assertEqual(el.clave_cruce(lista[puesto - 1]), clave, nombre)
                self.assertIn(el._corto(k), t)
        self.assertGreater(vistos, 100)

    def test_title_h1_robots_sin_cambios(self):
        for n, h in self.paginas.items():
            self.assertEqual(len(re.findall(r"<h1\b", h)), 1, n)
            self.assertIn('<meta name="robots" content="index, follow', h, n)
            self.assertIn(f'<link rel="canonical" href="https://terceracamara.es/diputados/{n}">', h, n)
