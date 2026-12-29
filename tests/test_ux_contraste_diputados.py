"""Contraste de la ruta, grupos del archivo XV y acceso a /investidura/. Sin red."""
import contextlib
import copy
import io
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

import build  # noqa: E402
import congreso_datos as cd  # noqa: E402
import legislatura as leg  # noqa: E402
import test_comparativa_xv_xvi as base  # noqa: E402

CSS = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")


def regla(selector):
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    out = {}
    encontrada = False
    for sel, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if sel.strip() == selector:
            encontrada = True
            for decl in cuerpo.split(";"):
                if ":" in decl:
                    k, v = decl.split(":", 1)
                    out[k.strip()] = v.strip()
    if not encontrada:
        raise AssertionError(f"falta la regla {selector}")
    return out


def variables(selector):
    return {k: v for k, v in regla(selector).items() if k.startswith("--")}


def temas():
    claro = variables(":root")
    # La primera regla :root solo ajusta los márgenes seguros; la paleta está
    # repartida entre las reglas :root.
    automatico = dict(claro)
    automatico.update(variables(':root:not([data-theme="light"])'))
    oscuro = dict(claro)
    oscuro.update(variables(':root[data-theme="dark"]'))
    return {"claro": claro, "oscuro automático": automatico, "oscuro manual": oscuro}


def resolver(valor, tema):
    m = re.fullmatch(r"var\((--[\w-]+)\)", valor)
    return tema[m.group(1)] if m else valor


def luminancia(color):
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", color), color
    canales = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lineales = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]


def contraste(a, b):
    x, y = sorted((luminancia(a), luminancia(b)))
    return (y + 0.05) / (x + 0.05)


class ContrasteRuta(unittest.TestCase):
    def test_formula_wcag(self):
        self.assertAlmostEqual(contraste("#000000", "#ffffff"), 21.0, places=2)
        self.assertAlmostEqual(contraste("#8e918f", "#eef0e8"), 2.77, places=2)

    def test_ruta_en_claro_y_oscuro(self):
        ruta = regla(".miga")
        actual = regla(".miga span[aria-current]")
        enlaces = regla(".miga a,.miga a:link,.miga a:visited,.miga a:hover,.miga a:focus,"
                        ".miga a:focus-visible,.miga a:active")
        self.assertEqual(ruta.get("opacity"), "1")
        self.assertEqual(actual.get("opacity"), "1")
        for nombre, tema in temas().items():
            for elemento, color in (
                ("ruta", ruta["color"]),
                ("actual", actual["color"]),
                ("enlace", enlaces["color"]),
                ("hover", "var(--red-ink)"),
            ):
                for fondo in ("--bg", "--surface", "--surface-2"):
                    with self.subTest(tema=nombre, elemento=elemento, fondo=fondo):
                        self.assertGreaterEqual(
                            contraste(resolver(color, tema), tema[fondo]), 5.5)

    def test_sin_subrayados(self):
        css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
        for sel, cuerpo in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if ".miga" in sel or ".inv-acceso" in sel:
                self.assertNotIn("underline", cuerpo, sel)


def pintar(fichas, estado=leg.CONSTITUIDAS):
    with base.copias(), tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as st:
        raiz = pathlib.Path(tmp)
        (raiz / "diputados").mkdir()
        st.enter_context(mock.patch.object(leg, "ESTADO_LEGISLATURA", estado))
        st.enter_context(mock.patch.object(build, "DIPUTADOS_DIR", raiz / "diputados"))
        st.enter_context(mock.patch.object(build, "DATOS_DIR", raiz / "datos"))
        st.enter_context(mock.patch.object(build, "FAQ_ELECCIONES", {}))
        st.enter_context(mock.patch.object(build, "log", lambda *a, **k: None))
        with contextlib.redirect_stdout(io.StringIO()):
            build.renderizar_diputados(fichas)
        return {p.relative_to(raiz).as_posix(): p.read_text(encoding="utf-8")
                for p in (raiz / "diputados").rglob("index.html")}


class DiputadosArchivo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.todas = base.fichas_xv()
        vistas = {}
        for f in cls.todas:
            vistas.setdefault(f["grupo"], f)
        cls.muestra = list(vistas.values())
        cls.paginas = pintar(cls.muestra)
        cls.s = BeautifulSoup(cls.paginas["diputados/index.html"], "html.parser")

    @staticmethod
    def datos(s):
        return {dt.get_text(" ", strip=True): dt.find_next_sibling("dd").get_text(" ", strip=True)
                for dt in s.select("dl.ficha dt")}

    def test_grupos_del_archivo_xv(self):
        esperados = {f["grupo"] for f in self.todas if f.get("grupo")}
        datos = self.datos(self.s)
        self.assertEqual(datos["Grupos"], f"{len(esperados)} (archivo XV Legislatura)")
        self.assertEqual(len(esperados), len(cd.GRUPOS))
        for etiqueta, valor in datos.items():
            if etiqueta.lower().startswith("grupos"):
                self.assertNotEqual(valor, "0")
        self.assertEqual(len(self.s.select(".leyenda-grupos li")), len(esperados))
        self.assertNotRegex(self.s.get_text(" ", strip=True), r"(?i)\bgrupos\s*:?\s*0\b")

    def test_cuenta_solo_grupos_presentes(self):
        fichas = copy.deepcopy(self.muestra[:2])
        sin = copy.deepcopy(self.muestra[2])
        sin["grupo"] = ""
        fichas.append(sin)
        s = BeautifulSoup(pintar(fichas)["diputados/index.html"], "html.parser")
        self.assertEqual(self.datos(s)["Grupos"], "2 (archivo XV Legislatura)")
        self.assertEqual(len(s.select(".leyenda-grupos li")), 2)

    def test_enlace_junto_al_aviso_superior(self):
        enlaces = self.s.select('a[href="/investidura/"]')
        self.assertEqual(len(enlaces), 1)
        acceso = enlaces[0].find_parent("p")
        self.assertIn("inv-acceso", acceso.get("class", []))
        aviso = self.s.select_one(".aviso-leg")
        self.assertIs(aviso.find_next_sibling(), acceso)
        entradilla = self.s.select_one(".entradilla")
        self.assertIs(entradilla.find_next_sibling(), aviso)
        self.assertIs(acceso.find_next_sibling(), self.s.select_one(".dip-busca"))
        self.assertIsNone(self.s.select_one('.cuerpo a[href="/investidura/"]'))

    def test_otras_paginas_y_estados(self):
        todos = BeautifulSoup(self.paginas["diputados/todos/index.html"], "html.parser")
        self.assertIsNone(todos.select_one('a[href="/investidura/"]'))
        self.assertIsNone(todos.select_one(".dip-busca"))
        for estado in (leg.DISUELTAS, leg.INVESTIDURA, leg.ORDINARIA):
            with self.subTest(estado=estado):
                s = BeautifulSoup(pintar(self.muestra[:1], estado)["diputados/index.html"],
                                  "html.parser")
                self.assertEqual(len(s.select('a[href="/investidura/"]')), 1)
                self.assertEqual(self.datos(s)["Grupos"], "1 (archivo XV Legislatura)")


if __name__ == "__main__":
    unittest.main()
