"""Tests de títulos únicos y deterministas para /votaciones/ (PR C, informe 62)."""

import html
import json
import pathlib
import re
import tempfile
import unittest
from unittest import mock

import build
import congreso_datos as cd


def _vot(fecha="2026-09-30", s=202, n=1, tipo="Proposiciones no de Ley.",
         asunto="", sub="", tot=None, asent=False):
    return {
        "f": fecha,
        "s": s,
        "n": n,
        "t": tipo,
        "a": asunto,
        "sub": sub,
        "tot": tot if tot is not None else [137, 175, 34, 4],
        "asent": asent,
        "g": {},
        "v": "",
        "url": "https://www.congreso.es/ejemplo.json",
    }


class TestVotacionesTitulos(unittest.TestCase):
    def test_formato_orden_y_tema_real_sin_palabras_huecas(self):
        muestra = [
            _vot(
                n=1,
                asunto="Proposición no de Ley del Grupo Parlamentario Popular en el Congreso, "
                       "para garantizar la correcta implementación del Pacto Europeo sobre Migración y Asilo.",
                tot=[137, 175, 34, 4],
            ),
            _vot(
                n=2,
                asunto="Proposición no de Ley del Grupo Parlamentario Socialista, para la puesta en marcha "
                       "de un instrumento europeo excepcional de contribución sobre los beneficios extraordinarios "
                       "de las empresas energéticas.",
                tot=[166, 176, 5, 3],
            ),
            _vot(
                n=6,
                tipo="Mociones consecuencia de interpelaciones urgentes.",
                asunto="Moción consecuencia de interpelación urgente del Grupo Parlamentario VOX, "
                       "sobre las medidas adoptadas en relación con la situación de interés para la "
                       "seguridad nacional en la ciudad de Ceuta.",
                tot=[33, 176, 138, 3],
            ),
            _vot(
                fecha="2026-06-11", s=185, n=37,
                tipo="Mociones consecuencia de interpelaciones urgentes.",
                asunto="Moción consecuencia de interpelación urgente del Grupo Parlamentario VOX, "
                       "sobre las medidas que va a tomar el Gobierno para garantizar la correcta educación "
                       "de los alumnos en el sistema educativo español.",
                tot=[33, 176, 138, 3],
            ),
            _vot(
                fecha="2026-09-23", s=200, n=11,
                tipo="Convalidación o derogación de Reales Decretos-leyes.",
                asunto="Tramitación como Proyecto de Ley por el procedimiento de urgencia del "
                       "Real Decreto-ley 23/2026, de 8 de septiembre, por el que se adoptan medidas "
                       "fiscales para la reconstrucción económica y social de la isla de La Palma.",
                tot=[340, 0, 5, 5],
            ),
            _vot(
                n=10,
                tipo="Debates de totalidad de iniciativas legislativas.",
                asunto="Votación de la enmienda a la totalidad de devolución al Proyecto de Ley Orgánica "
                       "de medidas en materia de violencia vicaria, presentada por el Grupo Parlamentario VOX.",
                tot=[34, 312, 0, 4],
            ),
            _vot(
                fecha="2026-06-11", s=185, n=42,
                tipo="Toma en consideración de Proposiciones de Ley de Comunidades y Ciudades Autónomas.",
                asunto="Proposición de Ley del Parlamento de Cataluña, de modificación de algunas "
                       "disposiciones normativas procesales con relación al derecho de morir dignamente.",
                tot=[180, 165, 0, 5],
            ),
        ]
        titulos = build.titulos_votaciones(muestra)
        self.assertEqual(len(set(titulos.values())), len(muestra))

        # A1: temas reales, nunca palabras huecas
        t_ener = titulos[build.pagina_votacion(muestra[1])]
        self.assertIn("energéticas", t_ener)
        self.assertNotIn("instrumento", t_ener.lower())

        t_ceuta = titulos[build.pagina_votacion(muestra[2])]
        self.assertIn("Ceuta", t_ceuta)
        self.assertNotIn("situación", t_ceuta.lower())

        t_edu = titulos[build.pagina_votacion(muestra[3])]
        self.assertIn("educación", t_edu)
        self.assertNotIn("sistema", t_edu.lower())

        # M2: La Palma y Enmienda de totalidad violencia vicaria
        t_palma = titulos[build.pagina_votacion(muestra[4])]
        self.assertIn("La Palma", t_palma)
        self.assertNotIn("Trámite", t_palma)

        t_vic = titulos[build.pagina_votacion(muestra[5])]
        self.assertIn("violencia vicaria", t_vic)
        self.assertTrue(t_vic.startswith("Enm"))

        # M1: sin «PL» ambiguo para Proyecto / Proposición
        t_morir = titulos[build.pagina_votacion(muestra[6])]
        self.assertTrue(t_morir.startswith("Ley "))
        self.assertNotIn("PL ", t_morir)

        for t in titulos.values():
            self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE)
            self.assertTrue(t.endswith(" | La Tercera Cámara"))

    def test_enmiendas_explicitan_enmienda_y_no_parecen_ley_rechazada(self):
        asunto_disc = (
            "Proyecto de Ley por la que se modifican el Texto Refundido de la Ley General "
            "de derechos de las personas con discapacidad y de su inclusión social."
        )
        asunto_ap9 = (
            "Proposición de Ley Orgánica de transferencia de la titularidad y competencias "
            "de la autopista del Atlántico (AP-9) a la Comunidad Autónoma de Galicia."
        )
        lote = [
            _vot(fecha="2026-07-14", s=192, n=i,
                 tipo="Dictámenes de Comisiones sobre iniciativas legislativas.",
                 asunto=asunto_disc, sub="Enmiendas presentadas.", tot=[171, 178, 0, 1])
            for i in range(1, 20)
        ] + [
            _vot(fecha="2026-09-16", s=198, n=i,
                 tipo="Enmiendas del Senado.",
                 asunto=asunto_disc, sub="Votación separada de las enmiendas.", tot=[171, 178, 0, 1])
            for i in range(21, 30)
        ] + [
            _vot(fecha="2026-06-25", s=191, n=12,
                 tipo="Enmiendas del Senado.",
                 asunto=asunto_ap9, sub="", tot=[180, 165, 0, 5]),
        ]
        titulos = build.titulos_votaciones(lote)
        valores = list(titulos.values())
        self.assertEqual(len(valores), len(set(valores)))
        for d in lote:
            t = titulos[build.pagina_votacion(d)]
            self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE)
            self.assertTrue(t.startswith("Enm. "), f"Debe explicitar enmienda: {t!r}")
            self.assertNotIn("PL ", t)
            self.assertNotIn("…", t)
            self.assertEqual(t.count("("), t.count(")"))
        for d in lote:
            if d["t"] == "Enmiendas del Senado.":
                self.assertTrue(titulos[build.pagina_votacion(d)].startswith("Enm. Senado"))
        t_ap9 = titulos[build.pagina_votacion(lote[-1])]
        self.assertIn("Senado", t_ap9)
        self.assertIn("AP-9", t_ap9)

    def test_voto_particular_y_senado_v198(self):
        asunto_ap9 = ("Proposición de Ley Orgánica de transferencia de la titularidad y competencias "
                      "de la autopista del Atlántico (AP-9) a la Comunidad Autónoma de Galicia.")
        asunto_disc = ("Proyecto de Ley por la que se modifican el Texto Refundido de la Ley General "
                       "de derechos de las personas con discapacidad y de su inclusión social.")
        lote = [
            _vot(fecha="2026-06-25", s=191, n=12, tipo="Dictámenes de Comisiones sobre iniciativas legislativas.",
                 asunto=asunto_ap9, sub="Votos particulares del Grupo Parlamentario Popular en el Congreso. Voto particular a la enmienda transaccional nº 5.",
                 tot=[170, 178, 0, 2]),
            _vot(fecha="2026-09-16", s=198, n=21, tipo="Enmiendas del Senado.", asunto=asunto_disc,
                 sub="Votación separada de las enmiendas. Enmienda al artículo primero dos.", tot=[171, 178, 0, 1]),
            _vot(fecha="2026-09-16", s=198, n=22, tipo="Enmiendas del Senado.", asunto=asunto_disc,
                 sub="Votación separada de las enmiendas. Enmiendas al artículo primero quince.", tot=[171, 178, 0, 1]),
        ]
        t = build.titulos_votaciones(lote)
        self.assertTrue(t[build.pagina_votacion(lote[0])].startswith("Voto part. AP-9"))
        for d in lote[1:]:
            self.assertTrue(t[build.pagina_votacion(d)].startswith("Enm. Senado"))
        self.assertEqual(len(set(t.values())), 3)
        for v in t.values():
            self.assertLessEqual(len(v), build.TITULO_VOTACION_TOPE)

    def test_colision_misma_fecha_y_numero_distinta_sesion(self):
        lote = [
            _vot(fecha="2026-07-14", s=192, n=1, asunto="Proposición de reforma del Reglamento del Congreso.", tot=[180, 170, 0, 0]),
            _vot(fecha="2026-07-14", s=193, n=1, asunto="Proposición de reforma del Reglamento del Congreso.", tot=[180, 170, 0, 0]),
        ]
        titulos = build.titulos_votaciones(lote)
        valores = list(titulos.values())
        self.assertEqual(len(set(valores)), 2)
        for t in valores:
            self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE)

    def test_renderizar_votaciones_html_unico_y_tope(self):
        asunto_rep = (
            "Proyecto de Ley por la que se modifican el Texto Refundido de la Ley General "
            "de derechos de las personas con discapacidad y de su inclusión social."
        )
        detalle_dict = {
            "2026-09-30-v202-1": _vot(
                fecha="2026-09-30", s=202, n=1,
                asunto="Proposición no de Ley del Grupo Parlamentario Popular en el Congreso, "
                       "para garantizar la correcta implementación del Pacto Europeo sobre Migración y Asilo.",
                tot=[137, 175, 34, 4],
            ),
            "2026-09-30-v202-2": _vot(
                fecha="2026-09-30", s=202, n=2,
                asunto="Proposición no de Ley del Grupo Parlamentario Socialista, para la puesta en marcha "
                       "de un instrumento europeo excepcional sobre beneficios de las empresas energéticas.",
                tot=[166, 176, 5, 3],
            ),
            "2026-07-14-v192-45": _vot(
                fecha="2026-07-14", s=192, n=45,
                tipo="Dictámenes de Comisiones sobre iniciativas legislativas.",
                asunto=asunto_rep, sub="Enmiendas presentadas.", tot=[171, 178, 0, 1],
            ),
            "2026-07-14-v192-46": _vot(
                fecha="2026-07-14", s=192, n=46,
                tipo="Dictámenes de Comisiones sobre iniciativas legislativas.",
                asunto=asunto_rep, sub="Enmiendas presentadas.", tot=[171, 178, 0, 1],
            ),
        }
        estado_fake = {"detalle": detalle_dict, "det_nombres": []}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            vot_dir = tmp_path / "votaciones"
            datos_dir = tmp_path / "datos"
            with mock.patch.object(build, "CONGRESO_ESTADO", estado_fake), \
                 mock.patch.object(build, "VOTACIONES_DIR", vot_dir), \
                 mock.patch.object(build, "DATOS_DIR", datos_dir):
                salidas = build.renderizar_votaciones([])

            self.assertEqual(len(salidas), 7)
            urls = {s["url"] for s in salidas}
            self.assertIn(f"{build.SITE_URL}votaciones/2026-09-30-v202-1.html", urls)
            self.assertIn(f"{build.SITE_URL}votaciones/2026-07-14-v192-45.html", urls)

            htmls = sorted(vot_dir.glob("*.html"))
            self.assertEqual(len(htmls), 7)
            titulos_vistos = []
            for f in htmls:
                txt = f.read_text(encoding="utf-8")
                m_t = re.search(r"<title>([^<]+)</title>", txt)
                m_og = re.search(r'<meta property="og:title" content="([^"]+)"', txt)
                m_tw = re.search(r'<meta name="twitter:title" content="([^"]+)"', txt)
                self.assertIsNotNone(m_t)
                self.assertIsNotNone(m_og)
                self.assertIsNotNone(m_tw)
                t = html.unescape(m_t.group(1))
                self.assertEqual(t, html.unescape(m_og.group(1)))
                self.assertEqual(t, html.unescape(m_tw.group(1)))
                self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE, f"{f.name}: {t!r} ({len(t)})")
                self.assertNotIn("…", t)
                self.assertNotRegex(m_t.group(1), r"&[a-zA-Z0-9#]+(?!;)")
                titulos_vistos.append(t)

            self.assertEqual(len(titulos_vistos), len(set(titulos_vistos)))

    def test_snapshot_real_si_existe(self):
        p = pathlib.Path(build.__file__).resolve().parent / "state" / "congreso.json"
        if not p.exists():
            self.skipTest("Sin snapshot de state/congreso.json en este checkout")
        estado = json.loads(p.read_text(encoding="utf-8"))
        if not estado.get("detalle"):
            self.skipTest("Sin snapshot de state/congreso.json en este checkout")
        detalle = cd.detalle_ordenado(estado)
        titulos = build.titulos_votaciones(detalle)
        valores = list(titulos.values())
        self.assertEqual(len(valores), len(detalle))
        self.assertEqual(len(set(valores)), len(detalle))
        for clave, t in titulos.items():
            self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE, f"{clave}: {t!r} ({len(t)})")
            self.assertNotIn("…", t)
            self.assertEqual(t.count("("), t.count(")"))
            self.assertNotRegex(t, r"\b(?:PL|LO)\b")


if __name__ == "__main__":
    unittest.main()
