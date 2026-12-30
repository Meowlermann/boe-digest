"""Aviso no bloqueante cuando una PR no actualiza docs/DIARIO.md."""
import pathlib
import subprocess
import sys
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))

import aviso_diario  # noqa: E402


class AvisoDiario(unittest.TestCase):
    def ejecutar(self, ficheros):
        return subprocess.run(
            [sys.executable, str(RAIZ / "tools" / "aviso_diario.py")],
            input=chr(10).join(ficheros) + chr(10), text=True,
            capture_output=True, check=False)

    def test_avisa_si_no_toca_el_diario(self):
        mensaje = aviso_diario.aviso(["build.py", "docs/DECISIONES.md"])
        self.assertTrue(mensaje.startswith("::warning "))
        self.assertIn("docs/DIARIO.md", mensaje)

    def test_no_avisa_si_toca_el_diario(self):
        self.assertIsNone(aviso_diario.aviso(
            ["build.py" + chr(10), "docs/DIARIO.md" + chr(10)]))

    def test_no_confunde_ficheros_parecidos(self):
        for f in ["DIARIO.md", "docs/DIARIO.md.bak", "otro/docs/DIARIO.md"]:
            with self.subTest(fichero=f):
                self.assertIsNotNone(aviso_diario.aviso([f]))

    def test_nunca_bloquea(self):
        sin = self.ejecutar(["README.md"])
        con = self.ejecutar(["README.md", "docs/DIARIO.md"])
        self.assertEqual(sin.returncode, 0)
        self.assertEqual(con.returncode, 0)
        self.assertIn("::warning", sin.stdout)
        self.assertNotIn("::warning", con.stdout)

    def test_ci_lo_ejecuta_en_paso_no_bloqueante(self):
        ci = (RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        paso = ci.split("- name: Aviso de docs de traspaso", 1)[1]
        self.assertIn("continue-on-error: true", paso.split("run:", 1)[0])
        self.assertIn("python tools/aviso_diario.py", paso)
