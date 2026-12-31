"""Publicar solo despliega desde main; la vista previa es un artefacto temporal."""
import ast
import itertools
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PUBLICAR = (RAIZ / ".github/workflows/publicar.yml").read_text(encoding="utf-8")
TOKEN = r"'[^']*'|&&|\|\||!=|==|[()!]|[A-Za-z_][\w.-]*"


def trabajo(nombre):
    m = re.search(rf"^  {re.escape(nombre)}:\n((?:(?:    .*|)\n)*)", PUBLICAR, re.M)
    if not m:
        raise AssertionError(f"no está el trabajo {nombre!r}")
    return m.group(1)


def condicion(bloque, sangria):
    esp = " " * sangria
    m = re.search(rf"^{esp}if: >-\n((?:{esp}  .+\n)+)", bloque, re.M)
    if m:
        return " ".join(linea.strip() for linea in m.group(1).splitlines())
    m = re.search(rf"^{esp}if: (.+)\n", bloque, re.M)
    if not m:
        raise AssertionError("falta la condición if")
    return m.group(1).strip()


def paso(nombre):
    m = re.search(
        rf"^      - name: {re.escape(nombre)}\n((?:        .*\n| *\n)*)",
        PUBLICAR,
        re.M,
    )
    if not m:
        raise AssertionError(f"no está el paso {nombre!r}")
    return m.group(1)


def evaluar(expresion, contexto):
    """Evalúa las condiciones de GitHub Actions usadas en estos casos."""
    resto = re.sub(TOKEN + r"|\s+", "", expresion)
    if resto:
        raise AssertionError(f"expresión no prevista: {expresion}")
    tokens = re.findall(TOKEN, expresion)
    salida = []
    valores = {}
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t == "always" and tokens[i + 1:i + 3] == ["(", ")"]:
            salida.append("True")
            i += 3
            continue
        if t in ("&&", "||", "!"):
            salida.append({"&&": " and ", "||": " or ", "!": " not "}[t])
        elif t.startswith("'") or t in ("(", ")", "!=", "=="):
            salida.append(t)
        else:
            if t not in contexto:
                raise AssertionError(f"valor de contexto desconocido: {t}")
            nombre = "v_" + re.sub(r"\W", "_", t)
            valores[nombre] = contexto[t]
            salida.append(nombre)
        i += 1
    arbol = ast.parse(" ".join(salida), mode="eval")
    return eval(compile(arbol, "<condicion>", "eval"), {"__builtins__": {}}, valores)


def contexto(ref="refs/heads/main", evento="workflow_dispatch", modo="render", desplegar=True, montado=True):
    if evento == "push":
        modo = None
        desplegar = None
    return {
        "github.ref": ref,
        "github.event_name": evento,
        "inputs.modo": modo,
        "inputs.desplegar": desplegar,
        "needs.construir.outputs.montado": "true" if montado else "",
        "steps.montar.outcome": "success" if montado else "failure",
        "steps.fuente.outputs.tipo": "workflow",
    }


class PublicarSoloMain(unittest.TestCase):
    def setUp(self):
        self.desplegar = condicion(trabajo("desplegar"), 4)
        self.previa = condicion(paso("Subir la vista previa"), 8)
        self.aviso = condicion(paso("Avisar de que no se despliega fuera de main"), 8)

    def test_guardia_en_el_trabajo_y_en_el_paso(self):
        self.assertTrue(self.desplegar.startswith("always() && github.ref == 'refs/heads/main' &&"))
        self.assertEqual(
            condicion(paso("Desplegar en GitHub Pages"), 8),
            "github.ref == 'refs/heads/main' && steps.fuente.outputs.tipo == 'workflow'",
        )
        # IndexNow solo se envía dentro del trabajo de despliegue.
        self.assertIn("- name: Avisar a los buscadores (IndexNow)", trabajo("desplegar"))
        self.assertEqual(PUBLICAR.count("actions/deploy-pages@"), 1)

    def test_fuera_de_main_nunca_despliega_y_avisa(self):
        for ref, evento, modo, desplegar in itertools.product(
            ["refs/heads/rediseno/sala-y-diario", "refs/heads/main-copia", "refs/tags/main", "refs/pull/1/merge"],
            ["push", "workflow_dispatch", "schedule", "workflow_call"],
            ["render", "diario", "archivo"],
            [True, False],
        ):
            with self.subTest(ref=ref, evento=evento, modo=modo, desplegar=desplegar):
                c = contexto(ref, evento, modo, desplegar)
                self.assertFalse(evaluar(self.desplegar, c))
                esperado = evento != "push" and desplegar
                self.assertEqual(bool(evaluar(self.aviso, c)), esperado)

    def test_main_conserva_su_comportamiento(self):
        for evento, modo, desplegar, montado in itertools.product(
            ["push", "workflow_dispatch", "schedule"],
            ["render", "diario", "archivo"],
            [True, False],
            [True, False],
        ):
            with self.subTest(evento=evento, modo=modo, desplegar=desplegar, montado=montado):
                c = contexto("refs/heads/main", evento, modo, desplegar, montado)
                self.assertEqual(bool(evaluar(self.desplegar, c)), montado and (evento == "push" or desplegar))
                self.assertFalse(evaluar(self.aviso, c))
        t = trabajo("desplegar")
        self.assertRegex(t, r"(?m)^    timeout-minutes: 20$")
        self.assertIn("group: pages", t)
        self.assertIn("\n  push:\n    branches: [main]\n", PUBLICAR)
        self.assertEqual(PUBLICAR.count("default: true"), 2)

    def test_aviso_en_registro_y_resumen(self):
        a = paso("Avisar de que no se despliega fuera de main")
        guion = a.split("        run: |\n", 1)[1]
        guion = "\n".join(linea[10:] for linea in guion.splitlines())
        with tempfile.TemporaryDirectory() as d:
            resumen = pathlib.Path(d) / "resumen.md"
            r = subprocess.run(
                ["bash", "-e", "-c", guion],
                env={**os.environ, "GITHUB_REF": "refs/heads/rediseno/sala-y-diario", "GITHUB_STEP_SUMMARY": str(resumen)},
                check=True, capture_output=True, text=True,
            )
            self.assertIn("No se despliega", r.stdout)
            self.assertIn("refs/heads/rediseno/sala-y-diario", r.stdout)
            self.assertIn("No se despliega", resumen.read_text(encoding="utf-8"))

    def test_vista_previa_como_artefacto(self):
        p = paso("Subir la vista previa")
        self.assertIn("uses: actions/upload-artifact@v4", p)
        self.assertIn("name: vista-previa", p)
        self.assertIn("path: _site/", p)
        self.assertIn("retention-days: 7", p)
        self.assertIn("if-no-files-found: error", p)
        self.assertNotIn("secrets.", p)
        for ref in ["refs/heads/main", "refs/heads/rediseno/sala-y-diario"]:
            self.assertTrue(evaluar(self.previa, contexto(ref, desplegar=False)))
            self.assertFalse(evaluar(self.previa, contexto(ref, desplegar=True)))
            self.assertFalse(evaluar(self.previa, contexto(ref, modo="diario", desplegar=False)))
            self.assertFalse(evaluar(self.previa, contexto(ref, modo="archivo", desplegar=False)))
            self.assertFalse(evaluar(self.previa, contexto(ref, desplegar=False, montado=False)))
            self.assertFalse(evaluar(self.previa, contexto(ref, evento="push")))

    def test_vista_previa_solo_lee_datos(self):
        guardar = paso("Guardar los datos (rama datos)")
        self.assertIn("if: always() && env.MODO != 'render'", guardar)
        for nombre, variable in [
            ("Traer los datos (rama datos)", "DATOS_RAMA"),
            ("Verificar", "VERIFICAR_REF_DATOS"),
        ]:
            m = re.search(variable + r": (?:origin/)?\$\{\{ (.+) \}\}", paso(nombre))
            self.assertIsNotNone(m, nombre)
            expresion = m.group(1)
            sufijo = " && 'datos' || 'datos-pruebas'"
            self.assertTrue(expresion.endswith(sufijo))
            base = expresion[: -len(sufijo)]
            casos = [
                (contexto(), "datos"),
                (contexto(evento="push"), "datos"),
                (contexto(modo="diario"), "datos"),
                (contexto("refs/heads/otra", desplegar=False), "datos"),
                (contexto("refs/heads/otra", desplegar=True), "datos-pruebas"),
                (contexto("refs/heads/otra", modo="diario", desplegar=False), "datos-pruebas"),
            ]
            for c, esperado in casos:
                obtenido = "datos" if evaluar(base, c) else "datos-pruebas"
                self.assertEqual(obtenido, esperado)
        # El valor del trabajo, que usan las escrituras, sigue sin cambiar.
        self.assertIn(
            "DATOS_RAMA: " + "$" + "{{ github.ref == 'refs/heads/main' && 'datos' || 'datos-pruebas' }}",
            trabajo("construir"),
        )

    def test_concurrencia_de_main_sin_cambios(self):
        m = re.search(r"^      group: \$\{\{ (.+) \}\}\n      cancel-in-progress: false", trabajo("construir"), re.M)
        self.assertIsNotNone(m)
        self.assertEqual(
            m.group(1),
            "(inputs.modo || 'render') != 'render' && 'escritura-datos' || "
            "(github.ref == 'refs/heads/main' && 'publicar-render' || format('publicar-render-{0}', github.ref))",
        )

    def test_yaml_si_pyyaml_esta_disponible(self):
        # PyYAML no es una dependencia del proyecto; las demás pruebas no lo necesitan.
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML no está instalado")
        doc = yaml.safe_load(PUBLICAR)
        eventos = doc.get("on", doc.get(True))
        self.assertEqual(eventos["push"], {"branches": ["main"]})
        self.assertIn("github.ref == 'refs/heads/main'", doc["jobs"]["desplegar"]["if"])
        previos = [p for p in doc["jobs"]["construir"]["steps"] if p.get("id") == "vista_previa"]
        self.assertEqual(len(previos), 1)
        self.assertEqual(previos[0]["with"]["retention-days"], 7)


if __name__ == "__main__":
    unittest.main()
