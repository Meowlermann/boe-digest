"""PR-U1 «Legislatura: estado único XVI constituida y fin de textos 29-N».

Estado único (disueltas / constituidas / investidura / ordinaria), textos en
«constituidas», tarjeta de Cortes (sin publicaciones hoy frente a fallo al
leer la fuente) y chequeo determinista de valido_hasta. Sin red."""
import datetime as dt
import importlib.util
import pathlib
import re
import sys
import unittest
from unittest import mock

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import build  # noqa: E402
import decretos_ley as dl  # noqa: E402
import elecciones as el  # noqa: E402
import legislatura as leg  # noqa: E402

HOY = dt.date(2026, 12, 28)
CADUCADO = "a la espera|pendientes de la JEC|está fijada|hasta que se constitu"


def verificador():
    spec = importlib.util.spec_from_file_location("verificar_u1", RAIZ / "tools" / "verificar.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Estado(unittest.TestCase):
    def test_configurado_en_constituidas(self):
        self.assertEqual(leg.ESTADO_LEGISLATURA, "constituidas")
        self.assertEqual(leg.ESTADOS, ("disueltas", "constituidas", "investidura", "ordinaria"))

    def test_estado_desconocido(self):
        with self.assertRaises(ValueError):
            leg.estado("otra")

    def test_cambio_entre_los_cuatro_estados(self):
        esperado = {
            "disueltas": ("Legislatura disuelta.", "está fijada", True),
            "constituidas": ("XVI Legislatura constituida.", "se constituyeron el 23 de diciembre de 2026", False),
            "investidura": ("XVI Legislatura: investidura.", "se constituyeron el 23 de diciembre de 2026", False),
            "ordinaria": ("XVI Legislatura.", "se constituyeron el 23 de diciembre de 2026", False),
        }
        for e, (etiqueta, frase, campana) in esperado.items():
            with self.subTest(e=e):
                aviso = leg.aviso_legislatura(e)
                self.assertIn(f"<b>{etiqueta}</b>", aviso)
                self.assertIn(frase, aviso)
                self.assertEqual(leg.campana_29n(e), campana)
                self.assertEqual(leg.bloque_portada(e) is None, e == "disueltas")
                self.assertEqual("Diputación Permanente" in leg.entradilla_decretos_ley(e), e == "disueltas")
                self.assertEqual("Pleno del Congreso" in leg.entradilla_decretos_ley(e), e != "disueltas")
                noche = "La noche del 29-N" in leg.aviso_elecciones(el.AVISO_NOCHE_29N, e)
                self.assertEqual(noche, e == "disueltas")
                self.assertEqual("XV Legislatura (disuelta)" == leg.etiqueta_buscador(e), e == "disueltas")

    def test_modulos_leen_el_mismo_estado(self):
        self.assertEqual(build.AVISO_LEGISLATURA, leg.aviso_legislatura())
        self.assertEqual(build.FRASE_CONSTITUCION, leg.frase_constitucion())
        self.assertEqual(build.CAMPANA_29N, leg.campana_29n())
        self.assertEqual(dl.ENTRADILLA, leg.entradilla_decretos_ley())
        self.assertEqual(el.AVISO_29N, leg.aviso_elecciones(el.AVISO_NOCHE_29N))
        for f in ("build.py", "decretos_ley.py", "elecciones.py", "tools/verificar.py"):
            self.assertIn("legislatura", (RAIZ / f).read_text(encoding="utf-8"), f)


class TextosConstituidas(unittest.TestCase):
    def test_aviso_en_pasado_y_archivo_xv(self):
        a = build.AVISO_LEGISLATURA
        self.assertIn("Las Cortes de la XVI Legislatura se constituyeron el 23 de diciembre de 2026.", a)
        self.assertIn("Las 350 fichas de diputados publicadas corresponden a la XV Legislatura (archivo)", a)
        self.assertIn("proclamación oficial de electos por la Junta Electoral Central en el BOE", a)
        for viejo in ("Legislatura disuelta", "está fijada", "se constituyen", "se constituirán"):
            self.assertNotIn(viejo, a)

    def test_portada(self):
        b = leg.bloque_portada()
        self.assertIn("Las Cortes de la XVI Legislatura se constituyeron el 23 de diciembre de 2026", b)
        self.assertIn("XV Legislatura (archivo)", b)
        self.assertIn('href="/investidura/"', b)
        self.assertIn("leg-banda", b)
        import portada
        puerta = portada.render_puerta_entrada()
        for href in ("#h-boe", "/normas/", "/empleo/"):
            self.assertIn(f'href="{href}"', puerta)
        self.assertNotIn("vt-banner", b)
        self.assertNotIn("¿Qué votó tu diputado?", b)
        self.assertEqual(build.linea_campana_portada(), "")
        src = (RAIZ / "build.py").read_text(encoding="utf-8")
        self.assertIn('"VOTACIONES_BANNER": (legislatura.bloque_portada()', src)
        self.assertIn("legislatura.rotulo_archivo_portada()", src)
        self.assertIn("Archivo de la XV Legislatura", leg.rotulo_archivo_portada())

    def test_diputados_y_hemiciclo(self):
        h = build.buscador_diputados([], {})
        self.assertIn("XV Legislatura (archivo) · XVI Legislatura constituida", h)
        fichas = [{"clave": "a", "grupo": "Grupo Parlamentario Popular en el Congreso"}]
        nota = leg.nota_hemiciclo(1, "PP 1")
        self.assertIn("Archivo de la XV Legislatura", nota)
        self.assertIn("ejerció", nota)
        self.assertNotIn("Cortes disueltas", nota)
        self.assertNotIn("hasta que se constituya", nota)
        self.assertIn("Cortes disueltas", leg.nota_hemiciclo(1, "PP 1", "disueltas"))
        pie = leg.pie_hemiciclo_portada(True)
        self.assertTrue(pie.startswith("Archivo de la XV Legislatura"))
        self.assertNotIn("hasta que se constituya", pie)
        self.assertIsNone(leg.pie_hemiciclo_portada(False))
        self.assertEqual(len(fichas), 1)

    def test_provincia_usa_el_mismo_aviso(self):
        src = (RAIZ / "build.py").read_text(encoding="utf-8")
        self.assertIn("""aviso_legislatura_actual() + '<dl class="ficha">'""", src)

    def test_elecciones(self):
        self.assertEqual(el._aviso_publicado() if not _hay_resultados() else "",
                         '<p class="elec-aviso"><b>Resultados oficiales:</b> pendientes de la JEC en el BOE. '
                         'Las Cortes de la XVI Legislatura se constituyeron el 23 de diciembre de 2026. '
                         'Las 350 fichas de diputados publicadas corresponden a la XV Legislatura (archivo).</p>')
        self.assertNotIn("La noche del 29-N", el.AVISO_29N)

    def test_decretos_ley(self):
        self.assertIn("el Pleno del Congreso tiene que convalidarlo o derogarlo", dl.ENTRADILLA)
        self.assertNotIn("Cortes disueltas", dl.ENTRADILLA)
        self.assertIn("con las Cortes disueltas, su Diputación Permanente",
                      leg.entradilla_decretos_ley("disueltas"))
        # Las etiquetas históricas de acuerdos de la Diputación Permanente no cambian.
        self.assertEqual(dl.ETIQUETAS_EXPEDIENTE[("Convalidado", "Diputación Permanente")],
                         "Convalidado por la Diputación Permanente")

    def test_bloque_de_cortes(self):
        dia = {"id": "2026-12-26", "cortes": {}}
        h = build.render_chamber_cards_ssr(dia)
        if "cortes-disueltas" in h:
            self.assertIn("se constituyeron el 23 de diciembre de 2026", h)
            self.assertIn("Pleno del Congreso", h)
            self.assertNotIn("Hasta que se constituyan", h)
            self.assertNotIn("Diputación Permanente", h)

    def test_sin_nombres_de_mesa(self):
        textos = " ".join([build.AVISO_LEGISLATURA, leg.bloque_portada(), leg.nota_hemiciclo(1, "PP 1"),
                           leg.rotulo_archivo_portada(), el.AVISO_29N])
        for palabra in ("Presidencia", "presidente del Congreso", "presidenta del Congreso", "Mesa de edad"):
            self.assertNotIn(palabra, textos)


def _hay_resultados():
    try:
        import resultados_29n as rs
        return bool(rs.cargar())
    except Exception:  # noqa: BLE001
        return False


class TarjetaCortes(unittest.TestCase):
    def test_sin_publicaciones_hoy(self):
        dia = {"id": "2026-12-26", "cortes": {"feed": [], "coverage": {"congreso": True}}}
        for h in (build.render_cortes_lead_ssr(dia, "ediciones/x.html"), build.render_cortes_feed_ssr(dia)):
            self.assertIn("Sin publicaciones oficiales hoy", h)
            self.assertNotIn("Fallo al leer la fuente", h)
            self.assertNotIn("no se ha podido verificar", h)
            self.assertIn("cortes-sin-publicaciones", h)

    def test_fallo_al_leer_la_fuente(self):
        for cortes in ({"feed": [], "coverage": {"congreso": False}}, {"feed": []}):
            dia = {"id": "2026-12-26", "cortes": cortes}
            for h in (build.render_cortes_lead_ssr(dia, "ediciones/x.html"), build.render_cortes_feed_ssr(dia)):
                self.assertIn("Fallo al leer la fuente", h)
                self.assertNotIn("Sin publicaciones oficiales hoy", h)
                self.assertIn("cortes-fallo-fuente", h)

    def test_con_piezas_no_cambia(self):
        dia = {"id": "2026-09-30", "cortes": {"feed": [{"chamber": "congreso", "headline": "H", "type": "T"}],
                                              "coverage": {"congreso": True}}}
        h = build.render_cortes_lead_ssr(dia, "ediciones/x.html")
        self.assertNotIn("Sin publicaciones oficiales hoy", h)
        self.assertNotIn("Fallo al leer la fuente", h)


class ValidoHasta(unittest.TestCase):
    def setUp(self):
        self.v = verificador()

    def test_vigente_hoy(self):
        self.assertEqual(self.v.comprobar_legislatura(RAIZ, HOY), [])
        self.assertEqual(leg.frases_caducadas(HOY), [])

    def test_el_ultimo_dia_todavia_vale(self):
        self.assertEqual(leg.frases_caducadas(leg.LIMITE_PROCLAMACION), [])

    def test_caducado(self):
        h = self.v.comprobar_legislatura(RAIZ, leg.LIMITE_PROCLAMACION + dt.timedelta(days=1))
        self.assertTrue(h)
        self.assertTrue(all(x["nivel"] == "grave" for x in h))
        self.assertTrue(any("portada-espera-proclamacion" in x["detalle"] for x in h))
        self.assertTrue(any("elecciones-resultados-pendientes" in x["detalle"] for x in h))

    def test_solo_las_frases_del_estado_actual(self):
        frases = (leg.FraseTemporal("vieja", ("disueltas",), dt.date(2026, 12, 23), "x"),)
        self.assertEqual(leg.frases_caducadas(HOY, "constituidas", frases), [])
        self.assertEqual(len(leg.frases_caducadas(HOY, "disueltas", frases)), 1)

    def test_cada_frase_declara_fecha(self):
        claves = [f.clave for f in leg.FRASES_TEMPORALES]
        self.assertEqual(len(claves), len(set(claves)))
        for f in leg.FRASES_TEMPORALES:
            self.assertIsInstance(f.valido_hasta, dt.date)
            self.assertTrue(f.estados and all(e in leg.ESTADOS for e in f.estados))
        publicadas = {f.clave for f in leg.FRASES_TEMPORALES if "constituidas" in f.estados}
        self.assertIn("aviso-legislatura-espera-proclamacion", publicadas)
        self.assertIn("portada-espera-proclamacion", publicadas)

    def test_el_chequeo_esta_en_el_verificador(self):
        src = (RAIZ / "tools" / "verificar.py").read_text(encoding="utf-8")
        self.assertIn('("legislatura", lambda: comprobar_legislatura(raiz))', src)

    def test_estado_desconocido_es_grave(self):
        import shutil
        import tempfile
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            shutil.copy(RAIZ / "congreso_datos.py", tmp / "congreso_datos.py")
            src = (RAIZ / "legislatura.py").read_text(encoding="utf-8").replace(
                "ESTADO_LEGISLATURA = CONSTITUIDAS", 'ESTADO_LEGISLATURA = "otra"')
            (tmp / "legislatura.py").write_text(src, encoding="utf-8")
            h = self.v.comprobar_legislatura(tmp, HOY)
            self.assertEqual(len(h), 1)
            self.assertEqual(h[0]["nivel"], "grave")
            self.assertIn("desconocido", h[0]["detalle"])
        finally:
            shutil.rmtree(tmp)


class Informe77(unittest.TestCase):
    """Arreglos del informe 77: textos de campaña en pasado y menciones de la XVI."""

    @classmethod
    def setUpClass(cls):
        cls.datos = el.cargar()

    def frase(self, n, a, nombre="Madrid", estado=None):
        c = {"escanos": n, "escanos_anterior": a}
        if estado is None:
            return el.frase_escanos(c, nombre, self.datos)
        with mock.patch.object(leg, "ESTADO_LEGISLATURA", estado):
            return el.frase_escanos(c, nombre, self.datos)

    def test_subida_madrid(self):
        h = self.frase(38, 37)
        self.assertIn("Madrid eligió <b>38</b> diputados", h)
        self.assertIn("El reparto cambió:</b> el 29-N hubo 38 escaños en juego, frente a los 37 de la XV Legislatura", h)
        self.assertNotIn("elige", h)
        self.assertNotIn("que acaba", h)

    def test_bajada_cadiz(self):
        h = self.frase(8, 9, "Cádiz")
        self.assertIn("Cádiz eligió <b>8</b> diputados", h)
        self.assertIn("hubo 8 escaños en juego, frente a los 9 de la XV Legislatura", h)

    def test_mismo_numero(self):
        h = self.frase(7, 7, "Asturias")
        self.assertIn("Asturias eligió <b>7</b> diputados", h)
        self.assertNotIn("reparto", h)

    def test_singular_ceuta_melilla(self):
        for nombre in ("Ceuta", "Melilla"):
            h = self.frase(1, 1, nombre)
            self.assertIn(f"{nombre} eligió <b>1</b> diputado", h)
        h = self.frase(1, 2, "Ceuta")
        self.assertIn("hubo 1 escaño en juego, frente a los 2 de la XV Legislatura", h)
        h = self.frase(2, 1, "Ceuta")
        self.assertIn("hubo 2 escaños en juego, frente al 1 de la XV Legislatura", h)

    def test_disueltas_conserva_el_presente(self):
        h = self.frase(38, 37, estado="disueltas")
        self.assertIn("Madrid elige <b>38</b> diputados", h)
        self.assertIn("de la legislatura que acaba", h)

    def test_aviso_elecciones_menciona_la_xvi(self):
        a = leg.aviso_elecciones(el.AVISO_NOCHE_29N)
        self.assertIn("pendientes de la JEC en el BOE.", a)
        self.assertIn("Las Cortes de la XVI Legislatura se constituyeron el 23 de diciembre de 2026.", a)
        self.assertIn("Las 350 fichas de diputados publicadas corresponden a la XV Legislatura (archivo).", a)
        self.assertEqual(leg.mencion_constitucion_elecciones("disueltas"), "")

    def test_hub_en_pasado(self):
        self.assertEqual(el._leg_anterior(), "la XV Legislatura")
        src = (RAIZ / "elecciones.py").read_text(encoding="utf-8")
        self.assertIn('{"Se eligieron" if pasado else "Se eligen"}', src)
        self.assertIn('{"repitieron" if pasado else "repiten"}', src)

    def test_enlace_del_decreto_sin_repetir_en_el_boe(self):
        a = build.AVISO_LEGISLATURA
        self.assertEqual(a.count("en el BOE"), 1)
        self.assertIn("Real Decreto 806/2026, de disolución y convocatoria</a>", a)
        self.assertEqual(leg.etiqueta_decreto_aviso("disueltas"), "Real Decreto 806/2026 en el BOE")
        b = build.buscador_diputados([], {})
        self.assertIn("Real Decreto 806/2026, de disolución y convocatoria</a>", b)

    def test_cobertura_sin_de_hoy(self):
        dia = {"cortes": {"coverage": {"nota": "Sin sesión de control nueva desde el miércoles 30 de septiembre de 2026."}}}
        oculto, h = build.render_coverage_note_ssr(dia)
        self.assertFalse(oculto)
        self.assertTrue(h.startswith("<b>Cobertura del Congreso:</b>"))
        with mock.patch.object(leg, "ESTADO_LEGISLATURA", "disueltas"):
            _, h = build.render_coverage_note_ssr(dia)
        self.assertTrue(h.startswith("<b>Cobertura de hoy:</b>"))


if __name__ == "__main__":
    unittest.main()
