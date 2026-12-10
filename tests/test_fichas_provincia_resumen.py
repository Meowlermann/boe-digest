"""PR B (B2): «Qué se pregunta sobre X en el Congreso» y «Lo que el BOE
publica sobre X» en las fichas /diputados/provincia-*.html: las cifras de
/provincias/X.html, el reparto por grupo firmante y las 5 más recientes con su
enlace oficial. Sin días ni estados calculados. Fixtures ficticios."""
import html as html_mod
import pathlib
import re
import sys
import unittest
from unittest import mock

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import build  # noqa: E402
import provincias as pv  # noqa: E402

CSS = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
FICHAS_PROV = sorted((RAIZ / "diputados").glob("provincia-*.html"))
fecha = build.fmt_date_es
esc = build.esc_attr


def _h(escritas, orales=(), fichas=()):
    return {"escritas": escritas, "orales": list(orales), "fichas": list(fichas), "slug_txt": build._slug_txt,
            "clave_nombre": lambda a: a.lower(), "grupo_corto": lambda g: {"GP": "PP", "GV": "Vox"}.get(g, g),
            "nombre_natural": lambda a: a, "url_ficha": lambda e: f"https://www.congreso.es/x?id={e}",
            "grupo_ficha": lambda f: "PP" if f else ""}


ESTADO = {"registros": {
    f"BOE-A-2026-{i}": {"fecha": f"2026-0{1 + i % 9}-1{i % 10}", "titulo": f"Convenio de prueba {i} con Huesca",
                        "cat": "convenio" if i % 2 else "otros", "provincias": ["huesca"], "ccaa": ["AR"]}
    for i in range(1, 8)}}


class Resumen(unittest.TestCase):
    def setUp(self):
        esc_ = {
            "1": {"t": "Obras en Huesca.", "a": ["ana uno"], "g": ["GP"], "pr": "2026-03-01", "c": "2026-04-01"},
            "2": {"t": "Tren de Huesca.", "a": ["eva dos", "gil tres"], "g": ["GP", "GV"], "pr": "2026-05-01"},
            "3": {"t": "Sin provincia.", "a": ["ana uno"], "g": ["GP"], "pr": "2026-06-01"},
        }
        fichas = [{"slug": "ana-uno", "clave": "ana uno", "circunscripcion": "Huesca", "grupo": "x"}]
        orales = [{"texto": "¿Y el hospital de Huesca?", "autor": "Ana Uno (PP)", "slug": "ana-uno",
                   "fecha": "2026-02-01", "edicion": "2026-02-01", "destinatario": ""}]
        with mock.patch.object(pv, "cargar", return_value=ESTADO):
            self.r = pv.resumen_fichas(_h(esc_, orales, fichas))["huesca"]

    def test_cifras_y_orden(self):
        r = self.r
        self.assertEqual(r["preguntas"], 3)                    # 2 escritas + 1 oral; la sin provincia, fuera
        self.assertEqual(r["propias"], 2)                      # la de ana uno y su oral
        self.assertEqual(r["periodo_preg"], ("2026-02-01", "2026-05-01"))
        self.assertEqual([it["fecha"] for it in r["recientes_preg"]], ["2026-05-01", "2026-04-01", "2026-02-01"])
        self.assertEqual(r["grupos"], [("PP", 3), ("Vox", 1)])
        self.assertEqual(r["boe"], 7)
        self.assertEqual(len(r["recientes_boe"]), 5)
        fechas = [x["fecha"] for x in r["recientes_boe"]]
        self.assertEqual(fechas, sorted(fechas, reverse=True))

    def test_html(self):
        h = pv.bloque_ficha_html(self.r, "Huesca", "huesca", esc, fecha)
        self.assertIn('<h2 id="prov-preguntas">Qué se pregunta sobre Huesca en el Congreso</h2>', h)
        self.assertIn('<h2 id="prov-boe">Lo que el BOE publica sobre Huesca</h2>', h)
        self.assertIn("<b>3</b> preguntas al Gobierno nombran Huesca en su título; <b>2</b> las firman", h)
        self.assertIn("Por grupo firmante: PP, 3 · Vox, 1.", h)
        self.assertIn("Una pregunta firmada por varios grupos cuenta en cada uno.", h)
        self.assertIn('href="https://www.congreso.es/x?id=2"', h)
        self.assertIn("Solo contamos las preguntas cuyo título menciona Huesca. Muchas preguntas que tratan de la provincia "
                      "no la nombran en el título, así que esta cifra no mide todo lo que se pregunta sobre ella.", h)
        self.assertIn("Periodo: de la primera coincidencia (", h)
        self.assertIn(f"({fecha('2026-02-01')}) a la última ({fecha('2026-05-01')})", h)
        self.assertIn("Secciones del BOE: I, «Disposiciones generales»; III, «Otras disposiciones».", h)
        self.assertIn('<span class="pf-id">BOE-A-2026-', h)
        self.assertIn("presentada el", h)
        self.assertIn("respondida el", h)
        self.assertNotIn("(PP) (PP)", h)                       # el grupo de la oral ya va en la firma
        self.assertIn('href="/provincias/huesca.html#preguntas"', h)
        self.assertIn('href="/provincias/huesca.html#boe"', h)
        self.assertEqual(h.count("https://www.boe.es/"), 5)
        for prohibido in ("<table", "tarjeta", " días", "pendiente", "desde hace"):
            self.assertNotIn(prohibido, h)

    def test_cero_una_frase_sin_lista(self):
        r = dict(self.r, preguntas=0, propias=0, grupos=[], recientes_preg=[], periodo_preg=("", ""),
                 boe=0, categorias=[], recientes_boe=[], periodo_boe=("", ""))
        h = pv.bloque_ficha_html(r, "Huesca", "huesca", esc, fecha)
        self.assertIn("<b>0</b> preguntas al Gobierno nombran Huesca en su título. Los datos que tenemos van del", h)
        self.assertIn("<b>0</b> disposiciones de las secciones I y III nombran Huesca en su título. Los datos "
                      "que tenemos van del", h)
        self.assertIn("Solo contamos las preguntas cuyo título menciona Huesca.", h)
        self.assertIn("Secciones del BOE: I,", h)
        self.assertNotIn("<ul", h)
        self.assertNotIn("Por grupo", h)

    def test_sin_resumen_no_sale(self):
        self.assertEqual(pv.bloque_ficha_html(None, "Huesca", "huesca", esc, fecha), "")


class Titulos(unittest.TestCase):
    def test_limite_es_el_de_preguntas_py(self):
        src = (RAIZ / "preguntas.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"\)\[:%d\]" % pv.LIMITE_TITULO_PREGUNTA, src)), 2)

    def test_entero_si_cabe(self):
        self.assertEqual(pv.titulo_pregunta("Obras en Huesca."), "Obras en Huesca.")

    def test_cortado_por_palabra_con_puntos_suspensivos(self):
        t = ("Comunicación efectuada desde el Gobierno y recibida el día " * 4)[:pv.LIMITE_TITULO_PREGUNTA]
        self.assertEqual(len(t), 220)
        r = pv.titulo_pregunta(t)
        self.assertTrue(r.endswith("…"))
        self.assertLess(len(r), 221)
        self.assertTrue(t.startswith(r[:-1]))
        self.assertEqual(t[len(r) - 1], " ")                    # el corte cae en un espacio
        self.assertNotIn(" …", r)

    def test_entidad_partida_por_el_corte(self):
        for corte in ("&#0", "&#03", "&#039", "&am"):
            t = ("palabra " * 40)[:220 - len(corte)] + corte
            self.assertEqual(len(t), 220)
            self.assertNotIn("&", pv.texto_oficial(t))             # /provincias/: solo se quita la entidad rota
            r = pv.titulo_pregunta(t)
            self.assertNotIn("&", r)
            self.assertTrue(r.endswith("…"), r[-20:])

    def test_entidades_decodificadas_una_vez(self):
        self.assertEqual(pv.texto_oficial("dossier &#039;Tertulianos&#039; &amp; Co"), "dossier 'Tertulianos' & Co")
        h = pv.bloque_ficha_html(
            {"nombre": "H", "preguntas": 1, "propias": 0, "periodo_preg": ("2026-01-01", "2026-01-01"),
             "periodo_preg_datos": ("", ""), "grupos": [("PP", 1)], "boe": 0, "periodo_boe": ("", ""),
             "periodo_boe_datos": ("", ""), "categorias": [], "recientes_boe": [],
             "recientes_preg": [{"fecha": "2026-01-01", "tipo": "Escrita", "propia": False, "externo": True,
                                 "titulo": pv.titulo_pregunta("El dossier &#039;Tertulianos&#039;"),
                                 "url": "https://x", "firmantes": [], "grupos": [], "cuando": ("presentada el", "")}]},
            "Huesca", "huesca", esc, fecha)
        self.assertIn("El dossier 'Tertulianos'", h)
        self.assertNotIn("&amp;#", h)
        self.assertNotIn("&#039", h)


class Estilo(unittest.TestCase):
    def test_sin_subrayados_ni_tarjetas(self):
        css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
        reglas = [(s.strip(), c.replace(" ", "")) for s, c in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
                  if ".prov-pf" in s or ".pf-" in s]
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
            self.assertIn(f".prov-pf a{e}", todos)


def _seccion(h, ancla):
    m = re.search(rf'<section class="prov-pf" aria-labelledby="{ancla}">(.*?)</section>', h, re.S)
    return m.group(1) if m else ""


@unittest.skipUnless(len(FICHAS_PROV) == 52 and (RAIZ / "provincias" / "madrid.html").exists(),
                     "hace falta el render completo")
class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pag = {p.name[len("provincia-"):-5]: p.read_text(encoding="utf-8") for p in FICHAS_PROV}
        cls.prov = {s: (RAIZ / "provincias" / f"{s}.html").read_text(encoding="utf-8") for s in cls.pag}

    def test_lugar(self):
        for s, h in self.pag.items():
            self.assertLess(h.index('id="prov-reparto"'), h.index('id="prov-preguntas"'), s)
            self.assertLess(h.index('id="prov-preguntas"'), h.index('id="prov-boe"'), s)
            self.assertLess(h.index('id="prov-boe"'), h.index('id="prov-faq"'), s)

    def test_preguntas_como_en_provincias(self):
        for s, h in self.pag.items():
            f, p = _seccion(h, "prov-preguntas"), self.prov[s]
            mp = re.search(r"<p>(\d+) preguntas al Gobierno nombran .*? en su título; (\d+) las firman", p)
            mf = re.search(r"<b>(\d+)</b> preguntas? al Gobierno nombran? .*? en su título; <b>(\d+)</b>", f)
            self.assertTrue(mp and mf, s)
            self.assertEqual(mf.groups(), mp.groups(), s)
            per_p = re.search(r'id="preguntas">.*?<p class="rk-nota">Periodo: del ([^<]+?) al ([^<]+?)\.</p>', p, re.S)
            self.assertIn(f"({per_p.group(1)}) a la última ({per_p.group(2)})", f, s)
            lista_p = re.search(r'id="preguntas">.*?<ul class="indice">(.*?)</ul>', p, re.S).group(1)
            hrefs_p = re.findall(r'<li[^>]*><a href="([^"]+)"', lista_p)[:5]
            hrefs_f = re.findall(r'<li><a href="([^"]+)"', f)
            self.assertEqual(hrefs_f, hrefs_p, s)
            for u in hrefs_f:
                self.assertTrue(u.startswith(("https://www.congreso.es/", "/ediciones/")), u)
            grupos = re.search(r"Por grupo firmante: (.*?)\.(?: Una|</p>)", f).group(1).split(" · ")
            cifras = [int(g.rsplit(", ", 1)[1]) for g in grupos]
            self.assertEqual(cifras, sorted(cifras, reverse=True), s)
            self.assertGreaterEqual(sum(cifras), int(mf.group(1)), s)

    def test_boe_como_en_provincias(self):
        for s, h in self.pag.items():
            f, p = _seccion(h, "prov-boe"), self.prov[s]
            n_p = re.search(r"<p>(\d+) disposiciones de las secciones I y III nombran", p).group(1)
            n_f = re.search(r"<b>(\d+)</b> disposici\w+ de las secciones I y III", f).group(1)
            self.assertEqual(n_f, n_p, s)
            por_tipo = re.search(r"Por tipo: (.*?)\.</p>", f).group(1).split(" · ")
            self.assertEqual(sum(int(x.rsplit(", ", 1)[1]) for x in por_tipo), int(n_f), s)
            ids = re.findall(r"BOE-A-\d{4}-\d+(?=</span>)", f)
            self.assertEqual(len(ids), min(5, int(n_f)), s)
            sec_p = re.search(r'id="boe">.*', p, re.S).group(0)
            for i in ids:
                self.assertIn(i, sec_p, s)
            for u in re.findall(r'<li><a href="([^"]+)"', f):
                self.assertTrue(u.startswith("https://www.boe.es/"), u)

    def test_sin_entidades_a_la_vista_y_cortes_con_puntos(self):
        for s, h in list(self.pag.items()) + list(self.prov.items()):
            self.assertNotIn("&amp;#", h, s)
            self.assertNotIn("&#039", h, s)
        for s, h in self.pag.items():
            for t in re.findall(r'<li><a href="https://www\.congreso\.es[^"]*"[^>]*>(.*?)</a>', h):
                self.assertLess(len(html_mod.unescape(t)), 222, s)
                if len(html_mod.unescape(t)) >= 190 and not re.search(r"[.)»\"?!]$", t):
                    self.assertTrue(t.endswith("…"), (s, t[-40:]))

    def test_boe_a_sin_partir(self):
        for s, h in self.pag.items():
            sec = _seccion(h, "prov-boe")
            ids = re.findall(r"BOE-A-\d{4}-\d+", " ".join(re.findall(r'<span class="pf-ref">(.*?)</span></span>', sec)))
            self.assertEqual(len(ids), len(re.findall(r'<span class="pf-id">BOE-A-\d{4}-\d+</span>', sec)), s)
        self.assertRegex(CSS, r"\.pf-id\{white-space:nowrap\}")

    def test_nada_calculado_y_cabecera_intacta(self):
        for s, h in self.pag.items():
            secs = _seccion(h, "prov-preguntas") + _seccion(h, "prov-boe")
            self.assertNotIn("<table", secs, s)
            # Lo que añadimos nosotros (cifras y líneas de detalle), no los títulos oficiales.
            propio = html_mod.unescape(" ".join(re.findall(r'<span class="pf-ref">(.*?)</span>', secs)
                                                + re.findall(r'<p class="pf-[a-z]+">(.*?)</p>', secs)))
            for prohibido in (" días", " día ", "pendiente", "desde hace", "plazo"):
                self.assertNotIn(prohibido, propio, s)
            self.assertEqual(len(re.findall(r"<h1\b", h)), 1, s)
            self.assertIn('<meta name="robots" content="index, follow', h, s)
            self.assertIn(f'<link rel="canonical" href="https://terceracamara.es/diputados/provincia-{s}.html">',
                          h, s)
