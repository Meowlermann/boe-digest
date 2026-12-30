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
            self.assertIn("Lo que te cambia", html)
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
            "__SSR_PUERTA_ENTRADA__",
            "__SSR_CIFRAS_PORTADA__",
            "__SSR_AHORA_BOE__",
            "__SSR_DESTACADOS_PORTADA__",
            "__SSR_VOTACIONES_BANNER__",
            'id="h-boe"',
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
            DIA_EJEMPLO, empleo_hoy=30, empleo_total=2650, fecha_corta="30 de diciembre", escanos=350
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
