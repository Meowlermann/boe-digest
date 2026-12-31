"""Tests deterministas para la nueva portada («puerta de entrada»).

Comprueba:
- Filtrado por fecha de caducidad en curated/portada_destacados.json.
- «Lo que te cambia» sin enlaces rotos (vacío en main; automático con temas.py).
- Longitud de <title> (≤60) y <meta name="description"> (≤155).
- Ausencia de cinta animada (.ticker) y presencia de «Ahora en el BOE» estático.
- Orden de bloques en primera pantalla y presencia de las tres cifras clave.
- Contrastes ≥4,5:1 en claro y oscuro para los colores de la portada.
- Limpieza de privacidad en comentarios de código.
"""

from __future__ import annotations

import copy
import json
import pathlib
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import build  # noqa: E402
import cifras_clave  # noqa: E402
import legislatura  # noqa: E402
import portada  # noqa: E402


def _lum(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contraste(fg: str, bg: str) -> float:
    l1, l2 = _lum(fg), _lum(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


DIA_EJEMPLO = {
    "id": "2026-12-30",
    "label": "30 dic",
    "boe": {
        "numero": "323",
        "fechaISO": "2026-12-30",
        "sourceUrl": "https://www.boe.es/boe/dias/2026/12/30/",
        "stories": [
            {
                "size": "lead",
                "cat": "fiscal",
                "ref": "BOE-A-2026-27001",
                "headline": "Hacienda adapta los modelos 232 y 237 de declaración",
                "standfirst": "Se modifican los diseños de registro para operaciones vinculadas.",
                "dept": "MINISTERIO DE HACIENDA",
            },
            {
                "size": "md",
                "cat": "laboral",
                "ref": "BOE-A-2026-27002",
                "headline": "Los municipios limítrofes podrán compartir servicios públicos",
                "standfirst": "Se regula el convenio tipo de cooperación local.",
                "dept": "MINISTERIO DE POLÍTICA TERRITORIAL",
            },
            {
                "size": "md",
                "cat": "otros",
                "ref": "BOE-A-2026-27003",
                "headline": "El Gobierno aprueba el perfil de consumo eléctrico de 2027",
                "standfirst": "Perfiles iniciales de consumo para comercializadoras.",
                "dept": "MINISTERIO PARA LA TRANSICIÓN ECOLÓGICA",
            },
            {
                "size": "md",
                "cat": "fiscal",
                "ref": "BOE-A-2026-27004",
                "headline": "Tarifa de último recurso de gas natural para el primer trimestre",
                "standfirst": "Actualización trimestral publicada en el BOE.",
                "dept": "MINISTERIO PARA LA TRANSICIÓN ECOLÓGICA",
            },
        ],
    },
    "cortes": {"feed": []},
}


class TestDestacadosCaducidad(unittest.TestCase):
    def test_curated_real_valido_y_en_rango(self):
        entradas = portada.cargar_destacados(hoy="2026-12-30")
        self.assertGreaterEqual(len(entradas), 4)
        self.assertLessEqual(len(entradas), 6)
        for e in entradas:
            self.assertTrue(e["href"].startswith("/"))
            self.assertRegex(e["caduca"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertNotIn("boletín", e["titulo"].lower())
            self.assertNotIn("boletín", e["descripcion"].lower())

    def test_filtra_caducadas_y_mantiene_vigentes(self):
        datos = {
            "esquema": 1,
            "entradas": [
                {"titulo": "Vieja", "href": "/vieja/", "caduca": "2026-12-29"},
                {"titulo": "Hoy justo", "href": "/hoy/", "caduca": "2026-12-30"},
                {"titulo": "Futura", "href": "/futura/", "caduca": "2027-02-01"},
                {"titulo": "Sin caduca", "href": "/rota/"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "destacados.json"
            p.write_text(json.dumps(datos), encoding="utf-8")
            vig = portada.cargar_destacados(hoy="2026-12-30", ruta=p)
            self.assertEqual([e["titulo"] for e in vig], ["Hoy justo", "Futura"])
            html = portada.render_destacados(hoy="2026-12-30", ruta=p)
            self.assertNotIn("Vieja", html)
            self.assertIn("/hoy/", html)
            self.assertIn("/futura/", html)
            # Cuando todas caducan, no se pinta el bloque.
            self.assertEqual(portada.render_destacados(hoy="2028-01-01", ruta=p), "")


class TestLoQueTeCambia(unittest.TestCase):
    def test_sin_modulo_temas_no_hay_enlaces_rotos(self):
        with mock.patch.dict(sys.modules, {"temas": None}):
            self.assertEqual(portada.temas_disponibles(), [])
            html = portada.render_puerta_entrada()
            self.assertNotIn("Lo que te cambia", html)
            self.assertNotIn("en preparación", html.lower())
            self.assertEqual(len(BeautifulSoup(html, "html.parser").select(".pa-enlace")), 3)
            self.assertNotIn("/pensiones/", html)

    def test_con_modulo_temas_muestra_pensiones_automaticamente(self):
        falso = types.ModuleType("temas")
        falso.cargar_temas = lambda carpeta=None: [
            {"slug": "pensiones", "ruta": "pensiones/", "titulo_corto": "Pensiones 2027"}
        ]
        with mock.patch.dict(sys.modules, {"temas": falso}):
            disp = portada.temas_disponibles()
            self.assertEqual(len(disp), 1)
            self.assertEqual(disp[0]["href"], "/pensiones/")
            html = portada.render_puerta_entrada()
            self.assertIn('href="/pensiones/"', html)
            self.assertIn("Pensiones 2027", html)

    def test_comprobar_fichero_descarta_rutas_inexistentes(self):
        falso = types.ModuleType("temas")
        falso.cargar_temas = lambda carpeta=None: [
            {"slug": "pensiones", "ruta": "pensiones/", "titulo_corto": "Pensiones 2027"}
        ]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"temas": falso}):
            raiz = pathlib.Path(tmp)
            self.assertEqual(portada.temas_disponibles(raiz=raiz, comprobar_fichero=True), [])
            (raiz / "pensiones").mkdir()
            (raiz / "pensiones" / "index.html").write_text("<html></html>", encoding="utf-8")
            self.assertEqual(len(portada.temas_disponibles(raiz=raiz, comprobar_fichero=True)), 1)


class TestSeoYOrdenPortada(unittest.TestCase):
    def test_titulo_y_descripcion_en_limites(self):
        titulo = build.build_title(DIA_EJEMPLO, edicion=False)
        desc = build.build_portada_description(DIA_EJEMPLO)
        self.assertLessEqual(len(titulo), 60)
        self.assertLessEqual(len(desc), 155)
        self.assertIn("La Tercera Cámara", titulo)
        self.assertIn("BOE", titulo)
        self.assertIn("oposiciones", titulo.lower())
        self.assertIn("Cortes", titulo)
        self.assertNotIn("boletín", (titulo + " " + desc).lower())

    def test_sin_cinta_animada_en_plantilla_y_ahora_boe_estatico(self):
        tpl = (RAIZ / "template.html").read_text(encoding="utf-8")
        self.assertNotIn("__SSR_TICKER__", tpl)
        self.assertNotIn('class="ticker"', tpl)
        self.assertIn("__SSR_AHORA_BOE__", tpl)
        ahora = portada.render_ahora_boe(DIA_EJEMPLO, "ediciones/2026-12-30.html")
        s = BeautifulSoup(ahora, "html.parser")
        self.assertIsNotNone(s.select_one("section.ahora-boe"))
        enlaces = s.select("section.ahora-boe a")
        self.assertEqual(len(enlaces), 3)
        self.assertEqual(enlaces[0]["href"], "/normas/BOE-A-2026-27001.html")

    def test_orden_primera_pantalla_y_accesos(self):
        tpl = (RAIZ / "template.html").read_text(encoding="utf-8")
        orden = [
            '<div class="portada-hero">',
            "__SSR_PUERTA_ENTRADA__",
            "__SSR_CIFRAS_PORTADA__",
            "__SSR_AHORA_BOE__",
            "__SSR_VOTACIONES_BANNER__",
            'id="h-boe"',
            "__SSR_DESTACADOS_PORTADA__",
            'id="h-cortes"',
        ]
        pos = [tpl.index(m) for m in orden]
        self.assertEqual(pos, sorted(pos))

        puerta = portada.render_puerta_entrada()
        s = BeautifulSoup(puerta, "html.parser")
        self.assertIsNotNone(s.select_one('form[action="/buscar/"] input[name="q"]'))
        for href in ("/empleo/", "/empleo/sueldos-funcionarios.html", "/investidura/", "/elecciones/2026/", "/diputados/", "#h-boe"):
            self.assertIsNotNone(s.select_one(f'a[href="{href}"]'), href)

    def test_tres_cifras_clave_reales(self):
        html = portada.render_cifras_portada(
            DIA_EJEMPLO, empleo_hoy=30, fecha_corta="30 de diciembre", escanos=350
        )
        s = BeautifulSoup(html, "html.parser")
        ul = s.select_one('ul.cifras-clave[data-n="3"]')
        self.assertIsNotNone(ul)
        valores = [b.get_text(strip=True) for b in ul.select(".cifra-valor")]
        self.assertEqual(valores, ["4", "30", "350"])
        self.assertEqual(cifras_clave.cifras_clave([]), "")

    def test_banda_legislatura_fina(self):
        b = legislatura.bloque_portada("constituidas")
        self.assertIsNotNone(b)
        self.assertTrue(b.startswith("<p "))
        self.assertIn("leg-banda", b)
        self.assertIn('href="/investidura/"', b)


class TestRigorCifrasYBuscador(unittest.TestCase):
    @staticmethod
    def pares(html):
        s = BeautifulSoup(html, "html.parser")
        return [(li.select_one(".cifra-valor").get_text(strip=True),
                 li.select_one(".cifra-etiqueta").get_text(strip=True))
                for li in s.select(".cifras-clave .cifra")]

    @staticmethod
    def comprobar_hoy(prueba, items):
        for item in items:
            textos = f'{item.get("etiqueta", "")} {item.get("nota", "")}'
            if re.search(r"\bhoy\b", textos, re.I):
                prueba.assertIn(item.get("fuente"), portada.FUENTES_CIFRAS_DIARIAS,
                                f"Cifra etiquetada «hoy» de una fuente no diaria: {item}")

    def test_con_convocatorias_hoy_usa_el_recuento_del_dia(self):
        estado = {"registros": {
            f"BOE-A-{i}": {"fecha": fecha, "tipo": "convocatoria",
                           "titulo": "Resolución por la que se convoca proceso selectivo",
                           "dept": "MINISTERIO", "epigrafe": ""}
            for i, fecha in enumerate(["2026-12-30", "2026-12-30", "2026-12-29"])
        }, "dias": {}}
        import empleo as em
        with mock.patch.object(em, "fecha_referencia", return_value="2026-12-30"):
            n = em.convocatorias_del_dia(estado, "2026-12-30")
        self.assertEqual(n, 2)
        items = portada.items_cifras_portada(DIA_EJEMPLO, empleo_hoy=n, nombramientos_hoy=7,
                                             fecha_corta="30 de diciembre")
        empleo_item = next(x for x in items if x["fuente"] == "empleo.convocatorias_del_dia")
        self.assertEqual((empleo_item["valor"], empleo_item["etiqueta"]),
                         ("2", "Convocatorias hoy"))
        pares = self.pares(portada.render_cifras_portada(DIA_EJEMPLO, empleo_hoy=n, nombramientos_hoy=7))
        self.assertIn(("2", "Convocatorias hoy"), pares)
        self.assertNotIn(("7", "Nombramientos y ceses hoy"), pares)

    def test_sin_convocatorias_hoy_muestra_otra_cifra_del_dia(self):
        items = portada.items_cifras_portada(DIA_EJEMPLO, empleo_hoy=0, nombramientos_hoy=7)
        self.assertEqual([(x["valor"], x["etiqueta"], x["fuente"]) for x in items[1:2]],
                         [("7", "Nombramientos y ceses hoy", "nombramientos.del_dia")])
        html = portada.render_cifras_portada(DIA_EJEMPLO, empleo_hoy=0, nombramientos_hoy=7)
        self.assertNotIn("Convocatorias de empleo", html)
        self.assertIn(("7", "Nombramientos y ceses hoy"), self.pares(html))

        dia = copy.deepcopy(DIA_EJEMPLO)
        dia["cortes"]["feed"] = [{"headline": "A"}, {"headline": "B"}]
        items = portada.items_cifras_portada(dia, empleo_hoy=0, nombramientos_hoy=0)
        self.assertEqual((items[1]["valor"], items[1]["etiqueta"], items[1]["fuente"]),
                         ("2", "Piezas de Cortes hoy", "cortes.feed"))

        html = portada.render_cifras_portada(DIA_EJEMPLO, empleo_hoy=0, nombramientos_hoy=0)
        self.assertEqual(self.pares(html), [("4", "Piezas del BOE hoy"),
                                           ("350", "Escaños del Congreso")])

    def test_build_no_pasa_totales_acumulados(self):
        src = (RAIZ / "build.py").read_text(encoding="utf-8")
        self.assertIn("nombramientos_hoy=len(_nomb_regs)", src)
        self.assertIn("emp_hoy = _em.convocatorias_del_dia(_est, _f_boe)", src)
        self.assertNotIn("empleo_total", src)
        self.assertNotIn("empleo_total", (RAIZ / "portada.py").read_text(encoding="utf-8"))

    def test_toda_cifra_hoy_viene_de_una_fuente_diaria(self):
        capturados = []
        original = portada.cifras_clave

        def capturar(items, etiqueta_lista="Cifras clave"):
            capturados.extend(items)
            return original(items, etiqueta_lista)

        dias = [DIA_EJEMPLO, {}]
        data = pathlib.Path(build.DATA_DIR)
        if data.is_dir():
            for f in sorted(data.glob("20*.json")):
                dias.append(json.loads(f.read_text(encoding="utf-8")))
        otro = copy.deepcopy(DIA_EJEMPLO)
        otro["boe"]["fechaISO"] = "2026-12-29"
        dias.append(otro)

        with mock.patch.object(portada, "cifras_clave", side_effect=capturar):
            for dia in dias:
                for empleo_hoy, nomb in ((3, 2), (3, 0), (0, 2), (0, 0)):
                    portada.render_cifras_portada(dia, empleo_hoy=empleo_hoy,
                                                  nombramientos_hoy=nomb)
                    portada.render_cifras_portada(dia, empleo_hoy=empleo_hoy,
                                                  nombramientos_hoy=nomb,
                                                  fecha_corta="30 de diciembre")
        self.assertTrue(capturados)
        self.comprobar_hoy(self, capturados)

        # La comprobación detecta un acumulado presentado como dato de hoy.
        with self.assertRaises(AssertionError):
            self.comprobar_hoy(self, [{"valor": "2650", "etiqueta": "Convocatorias hoy",
                                       "fuente": "empleo.registros"}])
        otro_items = portada.items_cifras_portada(otro, empleo_hoy=3, nombramientos_hoy=2)
        self.assertFalse(any("hoy" in (x["etiqueta"] + " " + x["nota"]).lower() for x in otro_items))

    def test_disposiciones_desarrolladas_coinciden_con_su_lista(self):
        items = portada.items_cifras_portada(DIA_EJEMPLO, empleo_hoy=0, nombramientos_hoy=5)
        por_fuente = {x["fuente"]: x for x in items}
        self.assertEqual(por_fuente["boe.stories"]["valor"], str(len(DIA_EJEMPLO["boe"]["stories"])))
        self.assertEqual(por_fuente["boe.stories"]["etiqueta"], "Piezas del BOE hoy")

    def test_un_solo_buscador_por_ancho(self):
        css = (RAIZ / "assets/style.css").read_text(encoding="utf-8")
        self.assertIn("@media (min-width:721px){\n body.portada .nav .nav-buscar{display:none}\n}", css)
        self.assertNotIn(".portada-buscar{display:none}", css)
        self.assertIn('placeholder="Buscar normas u oposiciones…"', portada.render_puerta_entrada())

    def test_formato_real_de_temas_y_accesos_completos(self):
        falso = types.ModuleType("temas")
        falso.cargar_temas = lambda carpeta=None: [{
            "slug": "pensiones", "ruta": "pensiones/", "miga": "Pensiones",
            "headline": "Pensiones 2027: cuánto suben, según el BOE",
            "enlace_portada": {"texto": "Pensiones 2027", "activo": True},
        }]
        with mock.patch.dict(sys.modules, {"temas": falso}):
            soup = BeautifulSoup(portada.render_puerta_entrada(), "html.parser")
        enlaces = soup.select(".pa-lista > li > a.pa-enlace")
        self.assertEqual(len(enlaces), 4)
        tema = soup.select_one('.pa-enlace[href="/pensiones/"]')
        self.assertIsNotNone(tema)
        self.assertIn("Pensiones 2027", tema.get_text())
        for li in soup.select(".pa-lista > li"):
            self.assertEqual(len(li.select("a")), 1)
            self.assertIsNotNone(li.select_one(".pa-flecha"))

    def test_ahora_muestra_resumen_existente_y_marca_ia(self):
        dia = copy.deepcopy(DIA_EJEMPLO)
        primero = dia["boe"]["stories"][0]
        primero["redaccion_ia"] = True
        html = portada.render_ahora_boe(dia, "ediciones/2026-12-30.html",
                                       resumen_fn=lambda s, n: s.get("standfirst", ""),
                                       marca_fn=lambda s: '<span class="ia-pieza">Titular con IA</span>')
        soup = BeautifulSoup(html, "html.parser")
        self.assertEqual(soup.select_one(".ahora-resumen").get_text(), primero["standfirst"])
        self.assertIn("Titular con IA", soup.select_one(".ahora-ia").get_text())

    def test_cifras_enlazan_a_secciones_y_conservan_fuentes(self):
        html = portada.render_cifras_portada(DIA_EJEMPLO, empleo_hoy=30)
        soup = BeautifulSoup(html, "html.parser")
        enlaces = soup.select(".cifra-nota a")
        self.assertEqual([a["href"] for a in enlaces], ["/normas/", "/empleo/", "/diputados/"])
        self.assertEqual([a.get_text().replace("\xa0", " ") for a in enlaces],
                         ["Ver normas →", "Ver convocatorias →", "Ver diputados →"])
        self.assertTrue(all(a.get("target") is None for a in enlaces))
        self.assertIn("BOE núm. 323", soup.select_one(".portada-fuentes").get_text())
        self.assertIn("Real Decreto 806/2026", soup.select_one(".portada-fuentes").get_text())


class TestContrastesYPrivacidad(unittest.TestCase):
    def test_pares_de_color_cumplen_4_5_en_claro_y_oscuro(self):
        pares = [
            # Claro (sobre #eef0e8 y #ffffff)
            ("edition-date claro", "#14171c", "#eef0e8"),
            ("dateline/red-ink claro", "#7a1414", "#eef0e8"),
            ("ink-soft claro", "#52585f", "#eef0e8"),
            ("vt-res aprobada claro", "#ffffff", "#1f733c"),
            ("vt-res rechazada claro", "#ffffff", "#c23b2e"),
            ("vt-res empate claro", "#ffffff", "#8a5d00"),
            # Oscuro (sobre #11131a y #1a1d24)
            ("edition-date oscuro", "#ece9e1", "#11131a"),
            ("dateline/red-ink oscuro", "#ffb3a9", "#11131a"),
            ("ink-soft oscuro", "#a8adb6", "#11131a"),
            ("vt-res aprobada oscuro", "#14171c", "#4fb874"),
            ("vt-res rechazada oscuro", "#14171c", "#e5685a"),
            ("vt-res empate oscuro", "#14171c", "#e0a93a"),
        ]
        for nombre, fg, bg in pares:
            with self.subTest(nombre=nombre):
                self.assertGreaterEqual(_contraste(fg, bg), 4.5, f"{nombre}: {_contraste(fg, bg):.2f}")

    def test_sin_apodo_en_comentarios_de_codigo(self):
        for rel in ("empleo_campos.py", "tests/test_empleo_llano.py"):
            txt = (RAIZ / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\bxavi\b", txt, re.I), rel)


if __name__ == "__main__":
    unittest.main()
