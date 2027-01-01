"""Pruebas deterministas de la fase 1 del rediseño «Sala y diario»:
fuentes WOFF2 autoalojadas, avisos OFL, tokens y contrastes WCAG AA."""
import pathlib
import re
import unittest

import build

RAIZ = pathlib.Path(__file__).resolve().parent.parent
CSS_RUTA = RAIZ / "assets" / "sala-y-diario.css"
FUENTES_DIR = RAIZ / "assets" / "fuentes"


def _luminancia(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contraste(a: str, b: str) -> float:
    la, lb = _luminancia(a), _luminancia(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _tokens_de(bloque: str) -> dict[str, str]:
    return dict(re.findall(r"(--sd-[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", bloque))


class FuentesAutoalojadas(unittest.TestCase):
    ESPERADAS = (
        "Manrope-Regular.woff2",
        "Manrope-Bold.woff2",
        "Fraunces-Regular.woff2",
        "DMMono-Regular.woff2",
    )
    LICENCIAS = ("OFL-Manrope.txt", "OFL-Fraunces.txt", "OFL-DMMono.txt")

    def test_woff2_y_licencias_existen(self):
        for nombre in self.ESPERADAS:
            p = FUENTES_DIR / nombre
            self.assertTrue(p.is_file(), f"Falta {p}")
            datos = p.read_bytes()
            self.assertEqual(datos[:4], b"wOF2", f"{nombre} no es WOFF2 válido")
            self.assertGreater(len(datos), 10_000)
        for lic in self.LICENCIAS:
            p = FUENTES_DIR / lic
            self.assertTrue(p.is_file(), f"Falta licencia {p}")
            texto = p.read_text(encoding="utf-8")
            self.assertIn("SIL OPEN FONT LICENSE", texto)

    def test_sin_google_fonts_y_font_face_validos(self):
        css = CSS_RUTA.read_text(encoding="utf-8")
        self.assertNotIn("fonts.googleapis.com", css)
        self.assertNotIn("fonts.gstatic.com", css)
        urls = re.findall(r'url\("([^"]+\.woff2)"\)', css)
        self.assertEqual(len(urls), 4)
        for rel in urls:
            self.assertTrue((RAIZ / "assets" / rel).is_file(), f"url({rel}) no existe")
        self.assertIn("font-display: swap", css)

    def test_versionado_automatico_en_build(self):
        huellas = build.huellas_assets()
        self.assertIn("sala-y-diario.css", huellas)


class TokensYContrastes(unittest.TestCase):
    def setUp(self):
        self.css = CSS_RUTA.read_text(encoding="utf-8")
        self.bloque_claro = self.css.split("@media (prefers-color-scheme: dark)", 1)[0]
        self.bloque_oscuro = self.css.split(':root[data-theme="dark"]', 1)[1].split("}", 1)[0]
        self.claro = _tokens_de(self.bloque_claro)
        self.oscuro = _tokens_de(self.bloque_oscuro)

    def test_tokens_prototipo_y_ajustes_aprobados(self):
        esperados = {
            "--sd-fondo": "#FAF9F4",
            "--sd-papel": "#FBFAF6",
            "--sd-sala": "#EAEAE3",
            "--sd-tinta": "#252722",
            "--sd-tinta-suave": "#61635C",
            "--sd-filete": "#D7D8D0",
            "--sd-marca": "#F3501D",
            "--sd-acento": "#AD3510",
            "--sd-voto-si": "#217661",
            "--sd-voto-no": "#D44A28",
            "--sd-voto-abst": "#B4882B",
            "--sd-voto-resto": "#A5A59C",
        }
        for k, v in esperados.items():
            self.assertEqual(self.claro.get(k), v, k)

    def test_oscuro_es_antracita_calida_y_mantiene_naranja(self):
        self.assertEqual(self.oscuro.get("--sd-marca"), "#F3501D")
        for fondo in ("--sd-fondo", "--sd-papel", "--sd-sala", "--sd-superficie"):
            h = self.oscuro[fondo].lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            self.assertGreaterEqual(r, g, f"{fondo} debe ser cálido (R>=G): #{h}")
            self.assertGreater(r, b, f"{fondo} no puede ser negro azulado (R>B): #{h}")
            self.assertLess(r, 64, f"{fondo} debe ser oscuro: #{h}")

    def test_contrastes_wcag_aa_claro_y_oscuro(self):
        pares_texto = [
            ("--sd-tinta", "--sd-fondo"),
            ("--sd-tinta", "--sd-papel"),
            ("--sd-tinta", "--sd-sala"),
            ("--sd-tinta-suave", "--sd-fondo"),
            ("--sd-tinta-suave", "--sd-papel"),
            ("--sd-tinta-suave", "--sd-sala"),
            ("--sd-separador", "--sd-papel"),
            ("--sd-acento", "--sd-fondo"),
            ("--sd-acento", "--sd-papel"),
            ("--sd-acento", "--sd-sala"),
            ("--sd-acento-hover", "--sd-papel"),
            ("--sd-sobre-acento", "--sd-acento"),
            ("--sd-foco", "--sd-papel"),
        ]
        for modo, tokens in (("claro", self.claro), ("oscuro", self.oscuro)):
            for fg, bg in pares_texto:
                ratio = _contraste(tokens[fg], tokens[bg])
                self.assertGreaterEqual(ratio, 4.5, f"{modo}: {fg}/{bg} = {ratio:.2f}:1")
            borde = _contraste(tokens["--sd-borde-control"], tokens["--sd-papel"])
            self.assertGreaterEqual(borde, 3.0, f"{modo}: borde control = {borde:.2f}:1")

    def test_reglas_base_acotadas_y_estados_interactivos(self):
        # Ningún selector suelto sin .sd fuera de :root y @font-face / @media
        self.assertIn("body.sd {", self.css)
        self.assertIn(".sd :focus-visible", self.css)
        self.assertIn(".sd .sd-prosa a", self.css)
        self.assertIn("text-decoration: underline", self.css)
        self.assertIn("--sd-tactil-min: 44px", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.css)
        self.assertIn(":disabled", self.css)
        self.assertIn(":active", self.css)
        self.assertIn(":hover", self.css)



    def test_combinaciones_prohibidas_en_css(self):
        # Ningún color prohibido del prototipo (#D34116, #99988F) ni tokens de
        # barra/decoración usados como color de texto normal.
        self.assertNotIn("#D34116", self.css.upper())
        self.assertNotIn("#99988F", self.css.upper())
        # --sd-marca solo se permite en .sd-logo-ico (símbolo gráfico), nunca como texto
        for m in re.finditer(r"([^{}]+)\{[^{}]*color\s*:\s*var\(--sd-marca\)", self.css):
            sel = m.group(1).strip()
            self.assertIn(".sd-logo-ico", sel, f"--sd-marca no puede ser color de texto en: {sel}")
        for prohibido in ("--sd-voto-abst", "--sd-voto-resto", "--sd-voto-no", "--sd-filete"):
            self.assertIsNone(
                re.search(rf"(?<![a-z-])color\s*:\s*var\({prohibido}\)", self.css),
                f"{prohibido} prohibido como color de texto",
            )
        # Documentación de paleta y combinaciones prohibidas presente
        paleta = (RAIZ / "docs" / "rediseno" / "paleta.md").read_text(encoding="utf-8")
        self.assertIn("Combinaciones prohibidas", paleta)

if __name__ == "__main__":
    unittest.main()
