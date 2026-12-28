"""Comparativa XV vs XVI y avisos cuando llega la proclamación de la JEC.

Los resultados de la XVI son FICTICIOS: salen de tests/ficticios_resultados/ y
tests/ficticios_senadores/ y se amplían aquí a las 52 circunscripciones. Solo se
escriben en carpetas temporales. Sin red."""
import contextlib
import copy
import datetime as dt
import importlib.util
import io
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))

import build  # noqa: E402
import comparativa_xv_xvi as cmp  # noqa: E402
import elecciones as el  # noqa: E402
import legislatura as leg  # noqa: E402
import resultados_29n as rs  # noqa: E402
import senadores as sn  # noqa: E402

FUENTE = {"id": "BOE-A-2099-00000",
          "titulo": "Resolución FICTICIA de prueba (resultados de las elecciones convocadas por Real Decreto 806/2026)",
          "literal": "BOE núm. 999, de 31/12/2099"}
CONTRADICCIONES = re.compile(
    r"pendientes? de (la )?(JEC|proclamaci[oó]n)|a la espera de la proclamaci[oó]n|"
    r"proclamaci[oó]n oficial de electos por la Junta Electoral Central en el BOE est[aá] pendiente|"
    r"pendiente de publicar", re.I)


def parciales():
    circs = [c["circunscripcion"] for c in el.cargar()["circunscripciones"]]
    fr = RAIZ / "tests" / "ficticios_resultados"
    r = rs.construir((fr / "jec_ficticia.xml").read_text(encoding="utf-8"),
                     (fr / "jec_ficticia.txt").read_text(encoding="utf-8"), FUENTE, circs)
    fs = RAIZ / "tests" / "ficticios_senadores"
    claras, dudosas = sn.parsear((fs / "jec_ficticia.txt").read_text(encoding="utf-8"), circs)
    return r, {"fuente": FUENTE, "provincias": claras, "excluidas": dudosas}


def circ_ficticia(reparto):
    candidaturas, electos = [], []
    for nombre, n in reparto:
        candidaturas.append({"nombre": nombre, "votos": "100", "escanos": str(n)})
        for _ in range(n):
            electos.append({"nombre": f"Don Ficticio Número {len(electos) + 1}", "formacion": rs.sigla(nombre)})
    return {"escanos": str(len(electos)), "candidaturas": candidaturas, "electos": electos}


def completos():
    """52 circunscripciones ficticias, partiendo de los dos juegos de fixtures."""
    r, s = parciales()
    r = {"fuente": r["fuente"], "circunscripciones": copy.deepcopy(r["circunscripciones"]), "excluidas": {}}
    s = {"fuente": s["fuente"], "provincias": copy.deepcopy(s["provincias"]), "excluidas": {}}
    xv = cmp.cargar_xv()
    modelo_sen = s["provincias"]["Soria"][0]["senadores"]
    for c in el.cargar()["circunscripciones"]:
        circ, n = c["circunscripcion"], c["escanos"]
        anteriores = xv[el.circ_congreso(circ)]
        if n == 1:
            reparto = [("Candidatura Ficticia A (FICT-A)", 1)]
        else:
            primero = cmp.canonica(anteriores[0])
            reparto = [(f"Candidatura de prueba ({primero})", n - 1),
                       ("Candidatura Ficticia A (FICT-A)", 1),
                       ("Candidatura Ficticia C sin escaño (FICT-C)", 0)]
        r["circunscripciones"][circ] = circ_ficticia(reparto)
        if circ not in s["provincias"]:
            def grupo(isla, cuantos):
                return {"isla": isla, "senadores": [
                    {**copy.deepcopy(modelo_sen[i % len(modelo_sen)]),
                     "nombre": f"Doña Ficticia Senadora {i + 1}"} for i in range(cuantos)]}
            if circ in sn.ISLAS:
                s["provincias"][circ] = [grupo(i, k) for i, k in sn.ISLAS[circ].items()]
            else:
                s["provincias"][circ] = [grupo(None, sn.SENADORES_CIUDAD.get(circ, sn.SENADORES_PROVINCIA))]
    return r, s


def fichas_xv():
    censo = json.loads(cmp.CENSO_XV.read_text(encoding="utf-8"))["censo"]
    out = []
    for clave, f in censo.items():
        out.append({**f, "clave": clave, "sigla": "", "votaciones": 0, "si": 0, "no": 0,
                    "abstencion": 0, "no_vota": 0, "emitidos": 0, "disidencias": 0,
                    "sesiones_asistidas": 0, "sesiones_totales": 0, "ultimos_votos": [],
                    "intervenciones": 0, "organos": {}, "ultimas_intervenciones": []})
    return out


@contextlib.contextmanager
def copias(resultados=None, senadores=None):
    """Carga las copias desde una carpeta temporal con los cargadores reales."""
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as st:
        base = pathlib.Path(tmp)
        for mod, nombre, datos in ((rs, "resultados_29n", resultados), (sn, "senadores_29n", senadores)):
            ruta, manual = base / f"{nombre}.json", base / f"{nombre}_manual.json"
            if datos is not None:
                ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
            original = mod.cargar

            def cargar(*a, _o=original, _r=ruta, _m=manual, **k):
                return _o(*a, **k) if a or k else _o(_r, _m)
            st.enter_context(mock.patch.object(mod, "cargar", cargar))
        yield base


def render(resultados=None, senadores=None, diputados=True):
    fichas = fichas_xv()
    with copias(resultados, senadores), tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as st:
        base = pathlib.Path(tmp)
        st.enter_context(mock.patch.object(leg, "ESTADO_LEGISLATURA", leg.CONSTITUIDAS))
        st.enter_context(mock.patch.object(build, "ELECCIONES_DIR", base / "elecciones" / "2026"))
        st.enter_context(mock.patch.object(build, "DIPUTADOS_DIR", base / "diputados"))
        st.enter_context(mock.patch.object(build, "DATOS_DIR", base / "datos"))
        st.enter_context(mock.patch.object(build, "FAQ_ELECCIONES", {}))
        st.enter_context(mock.patch.object(build, "log", lambda *a, **k: None))
        (base / "elecciones").mkdir()
        (base / "diputados").mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            build.renderizar_elecciones(fichas)
            if diputados:
                build.renderizar_diputados(fichas)
        paginas = {}
        for p in (base / "elecciones" / "2026").glob("*.html"):
            paginas["elecciones/2026/" + p.name] = p.read_text(encoding="utf-8")
        for p in list((base / "diputados").glob("provincia-*.html")) + [base / "diputados" / "index.html"]:
            if p.exists():
                paginas["diputados/" + p.name] = p.read_text(encoding="utf-8")
        portada = leg.bloque_portada()
        return paginas, portada


def texto(h):
    s = BeautifulSoup(h, "html.parser")
    for x in s(["script", "style"]):
        x.decompose()
    return " ".join(s.get_text(" ", strip=True).split())


def filas_tabla(seccion, n=0):
    tabla = BeautifulSoup(seccion, "html.parser").find_all("table")[n]
    out = []
    for tr in tabla.find("tbody").find_all("tr"):
        th = tr.find("th")
        detalle = th.find("span")
        if detalle:
            detalle.extract()
        out.append([th.get_text(strip=True)] + [td.get_text(strip=True) for td in tr.find_all("td")])
    return out


class Calculo(unittest.TestCase):
    def setUp(self):
        self.xv = {"Madrid": ["PP", "PP", "PSOE", "SUMAR", "VOX"]}
        self.r = {"fuente": FUENTE, "circunscripciones": {"Madrid": circ_ficticia([
            ("Partido Popular (PP)", 3), ("Partido Socialista (PSOE)", 1),
            ("VOX (VOX)", 0), ("Nuevo Partido Ficticio (NPF)", 1)])}}

    def test_variaciones_y_partidos_que_entran_y_salen(self):
        self.xv["Madrid"].append("SUMAR")
        c = cmp.comparar(self.xv, self.r, ["Madrid"])
        d = {f["partido"]: (f["xv"], f["xvi"], f["dif"]) for f in c["filas"]}
        self.assertEqual(d, {"PP": (2, 3, "+1"), "PSOE": (1, 1, "="), "SUMAR": (2, 0, "−2"),
                             "VOX": (1, 0, "−1"), "NPF": (0, 1, "+1")})
        self.assertEqual((c["xv"], c["xvi"]), (6, 5))
        h = cmp.provincia_html(self.r, "Madrid", "Madrid", self.xv)
        self.assertIn("Solo con escaños en la XVI", h)
        self.assertIn("Solo con escaños en la XV", h)
        self.assertIn("Cambió el número de escaños:", h)

    def test_diferencia(self):
        self.assertEqual([cmp.diferencia(1, 3), cmp.diferencia(3, 1), cmp.diferencia(2, 2)],
                         ["+2", "−2", "="])

    def test_normalizacion_sin_fusiones(self):
        self.assertEqual(cmp.clave("EH Bildu"), cmp.clave("  EH" + chr(160) + "BILDU "))
        self.assertEqual(cmp.clave("PsdeG-PSOE"), cmp.clave("PSOE"))
        self.assertEqual(cmp.clave("PSC-PSOE"), cmp.clave("PSC"))
        self.assertNotEqual(cmp.clave("PSC"), cmp.clave("PSOE"))
        self.assertEqual(cmp.clave("JxCAT-JUNTS"), cmp.clave("JUNTS"))
        for a, b in (("SUMAR", "FA"), ("UPN", "UPN-PP"), ("CCa", "CCa-1.ºCAN"), ("JUNTS", "JxCat")):
            self.assertNotEqual(cmp.clave(a), cmp.clave(b))

    def test_censo_xv_completo(self):
        xv = cmp.cargar_xv()
        self.assertEqual(len(xv), 52)
        self.assertEqual(sum(len(v) for v in xv.values()), 350)
        for c in el.cargar()["circunscripciones"]:
            self.assertEqual(len(xv[el.circ_congreso(c["circunscripcion"])]), c["escanos_anterior"])

    def test_sin_cambio_de_total_no_hay_nota(self):
        xv = {"Ceuta": ["PP"]}
        r = {"fuente": FUENTE, "circunscripciones": {"Ceuta": circ_ficticia([("Partido Popular (PP)", 1)])}}
        h = cmp.provincia_html(r, "Ceuta", "Ceuta", xv)
        self.assertNotIn("Cambió el número", h)
        self.assertEqual(filas_tabla(h), [["PP", "1", "1", "="]])

    def test_escape_y_determinismo(self):
        xv = {"Ceuta": ["<A&B>"]}
        r = {"fuente": FUENTE, "circunscripciones": {"Ceuta": circ_ficticia([("<X&Y>", 1)])}}
        a = cmp.provincia_html(r, "Ceuta", "Ceuta", xv)
        self.assertEqual(a, cmp.provincia_html(r, "Ceuta", "Ceuta", xv))
        self.assertIn("&lt;X&amp;Y&gt;", a)
        self.assertNotIn("<X&Y>", a)

    def test_sin_censo_no_se_inventa(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(cmp.cargar_xv(pathlib.Path(tmp) / "no.json"))
        self.assertEqual(cmp.provincia_html(self.r, "Madrid", "Madrid", None), "")


class SinResultados(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.portada = render()

    def test_sin_comparativa(self):
        self.assertEqual(len(self.p), 53 + 53)
        for n, h in self.p.items():
            self.assertNotIn('id="comparativa-xv-xvi"', h, n)

    def test_avisos_de_espera_y_archivo(self):
        for n, h in self.p.items():
            t = texto(h)
            if n.startswith("elecciones/"):
                self.assertIn("Resultados oficiales: pendientes de la JEC en el BOE.", t, n)
            else:
                self.assertIn("a la espera de la proclamación oficial de electos", t, n)
            self.assertIn("XV Legislatura (archivo)", t, n)
        self.assertIn("está pendiente", self.portada)
        for n, h in self.p.items():
            if n.startswith("diputados/provincia-"):
                self.assertIn('id="prov-reparto"', h, n)


class ConResultados(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.s = completos()
        cls.p, cls.portada = render(cls.r, cls.s)
        cls.xv = cmp.cargar_xv()

    def test_fixtures_validos(self):
        self.assertEqual(rs.validar(self.r), [])
        self.assertEqual(sn.validar(self.s), [])
        self.assertEqual(len(self.r["circunscripciones"]), 52)
        self.assertEqual(len(self.s["provincias"]), 52)

    def test_52_circunscripciones(self):
        circs = el.cargar()["circunscripciones"]
        self.assertEqual(len(circs), 52)
        for c in circs:
            circ = c["circunscripcion"]
            slug = build._slug_txt(el.circ_congreso(circ))
            esperado = cmp.comparar(self.xv, self.r, [circ])
            for n in (f"elecciones/2026/{slug}.html", f"diputados/provincia-{slug}.html"):
                with self.subTest(n=n):
                    soup = BeautifulSoup(self.p[n], "html.parser")
                    secs = soup.select("#comparativa-xv-xvi")
                    self.assertEqual(len(secs), 1)
                    sec = secs[0]
                    filas = filas_tabla(str(sec))
                    self.assertEqual(filas, [[f["partido"], str(f["xv"]), str(f["xvi"]), f["dif"]]
                                             for f in esperado["filas"]])
                    self.assertEqual(sum(int(f[1]) for f in filas), c["escanos_anterior"])
                    self.assertEqual(sum(int(f[2]) for f in filas), c["escanos"])
                    for tr in sec.select("tr"):
                        self.assertEqual(len(tr.find_all(["th", "td"], recursive=False)), 4)
                    self.assertEqual(bool(sec.select(".cmp-cambio")), c["escanos"] != c["escanos_anterior"])
                    self.assertNotIn("tarjeta", str(sec))

    def test_cambios_de_madrid_y_cadiz(self):
        self.assertIn("Madrid tenía 37 escaños en la XV Legislatura y tiene 38 escaños en la XVI (+1).",
                      texto(self.p["elecciones/2026/madrid.html"]))
        self.assertIn("Cádiz tenía 9 escaños en la XV Legislatura y tiene 8 escaños en la XVI (−1).",
                      texto(self.p["elecciones/2026/cadiz.html"]))

    def test_hub_total_y_desglose(self):
        soup = BeautifulSoup(self.p["elecciones/2026/index.html"], "html.parser")
        sec = soup.select_one("#comparativa-xv-xvi")
        self.assertIsNotNone(sec)
        self.assertIn("Total de España", sec.get_text())
        filas = filas_tabla(str(sec), 0)
        self.assertEqual(sum(int(f[1]) for f in filas), 350)
        self.assertEqual(sum(int(f[2]) for f in filas), 350)
        d = {f[0]: f for f in filas}
        self.assertEqual(d["PSOE"][1], "102")
        self.assertEqual(d["PSC"][1], "19")
        desglose = filas_tabla(str(sec), 1)
        self.assertEqual(len(desglose), 52)
        enlaces = [a["href"] for a in sec.find_all("table")[1].find_all("a")]
        self.assertEqual(len(enlaces), 52)
        for e in enlaces:
            ruta, ancla = e.lstrip("/").split("#")
            self.assertIn(ruta, self.p)
            self.assertIn(f'id="{ancla}"', self.p[ruta])
        for tr in sec.select("tr"):
            self.assertEqual(len(tr.find_all(["th", "td"], recursive=False)), 4)

    def test_sin_avisos_contradictorios_ni_textos_rotos(self):
        self.assertEqual(len(self.p), 106)
        for n, h in list(self.p.items()) + [("portada", self.portada)]:
            with self.subTest(n=n):
                t = texto(h)
                self.assertIsNone(CONTRADICCIONES.search(t), CONTRADICCIONES.search(t) and
                                  t[max(0, CONTRADICCIONES.search(t).start() - 80):
                                    CONTRADICCIONES.search(t).end() + 80])
                self.assertIn("ha publicado en el BOE" if not n.startswith("elecciones/")
                              else "publicados por la JEC", t)
                self.assertIn("XV Legislatura (archivo)", t)
                self.assertNotRegex(t, r"\{\{|\}\}|\bNone\b|\bnan\b")
                self.assertNotRegex(h, r"\{\{[A-Z_]+\}\}")
                for sec in BeautifulSoup(h, "html.parser").select("#comparativa-xv-xvi"):
                    self.assertNotIn("boletín", sec.get_text().lower())
        for c in el.cargar()["circunscripciones"]:
            slug = build._slug_txt(el.circ_congreso(c["circunscripcion"]))
            self.assertIn('id="tus-senadores"', self.p[f"diputados/provincia-{slug}.html"])
            self.assertIn('id="resultados"', self.p[f"elecciones/2026/{slug}.html"])


class Parciales(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.s = parciales()
        cls.p, _ = render(cls.r, cls.s, diputados=False)

    def test_parcial_no_se_presenta_como_total(self):
        h = self.p["elecciones/2026/index.html"]
        t = texto(h)
        self.assertIn("Comparativa parcial: suma de 2 de las 52 circunscripciones", t)
        self.assertIn("No es el total de España.", t)
        self.assertNotRegex(t, CONTRADICCIONES)
        for slug in ("albacete", "soria"):
            self.assertIn('id="comparativa-xv-xvi"', self.p[f"elecciones/2026/{slug}.html"])
        madrid = self.p["elecciones/2026/madrid.html"]
        self.assertNotIn('id="comparativa-xv-xvi"', madrid)
        self.assertIn("Esta página no incluye los resultados de esta circunscripción", texto(madrid))
        self.assertNotRegex(texto(madrid), CONTRADICCIONES)

    def test_solo_una_camara(self):
        with copias(self.r, None):
            t = texto(leg.aviso_legislatura())
            self.assertIn("diputados electos", t)
            self.assertNotIn("senadores electos", t)
        with copias(None, self.s):
            t = texto(leg.aviso_legislatura())
            self.assertIn("senadores electos", t)
            self.assertNotRegex(t, CONTRADICCIONES)

    def test_copia_invalida_mantiene_el_aviso(self):
        malo = copy.deepcopy(self.r)
        malo["fuente"]["id"] = "no-valido"
        with copias(malo, None):
            self.assertIn("pendientes de la JEC en el BOE", texto(el._aviso_publicado()))
            self.assertIn("a la espera de la proclamación", texto(build.aviso_legislatura_actual()))

    def test_verificador_retira_frases_ya_no_publicadas(self):
        spec = importlib.util.spec_from_file_location("verificar_cmp", RAIZ / "tools" / "verificar.py")
        v = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(v)
        despues = leg.LIMITE_PROCLAMACION + dt.timedelta(days=1)
        with tempfile.TemporaryDirectory() as tmp:
            raiz = pathlib.Path(tmp)
            (raiz / "curated").mkdir()
            self.assertTrue(v.comprobar_legislatura(raiz, despues))
            (raiz / "curated" / "resultados_29n.json").write_text(json.dumps(self.r), encoding="utf-8")
            (raiz / "curated" / "senadores_29n.json").write_text(json.dumps(self.s), encoding="utf-8")
            # La proclamación retira sus avisos; las frases de /investidura/
            # son independientes y siguen protegidas por su valido_hasta.
            restantes = v.comprobar_legislatura(raiz, despues)
            self.assertEqual(len(restantes), 2)
            for clave in ("investidura-sin-candidato", "investidura-gobierno-en-funciones"):
                self.assertTrue(any(f"«{clave}»" in h["detalle"] and h["nivel"] == v.GRAVE
                                    for h in restantes), clave)

    def test_css(self):
        css = (RAIZ / "assets" / "style.css").read_text(encoding="utf-8")
        reglas = [(a, b) for a, b in re.findall(r"([^{}]+)\{([^}]*)\}", css) if ".cmp" in a]
        self.assertTrue(reglas)
        for a, b in reglas:
            self.assertNotIn("underline", b, a)
            self.assertNotIn("box-shadow", b, a)
            self.assertNotIn("border-radius", b, a)


if __name__ == "__main__":
    unittest.main()
