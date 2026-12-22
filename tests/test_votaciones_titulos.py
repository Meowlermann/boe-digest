"""Tests de títulos únicos y deterministas para /votaciones/ (PR C)."""

import html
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
    def test_formato_orden_y_longitud_basico(self):
        muestra = [
            _vot(
                n=1,
                asunto="Proposición no de Ley del Grupo Parlamentario Popular en el Congreso, "
                       "para garantizar la correcta implementación del Pacto Europeo sobre Migración y Asilo.",
                tot=[137, 175, 34, 4],
            ),
            _vot(
                n=2,
                tipo="Convalidación o derogación de Reales Decretos-leyes.",
                asunto="Real Decreto-ley 14/2026, de 9 de junio, de medidas de promoción del uso "
                       "del transporte público colectivo por parte de la juventud.",
                tot=[180, 165, 5, 0],
            ),
            _vot(
                n=3,
                tipo="Convalidación o derogación de Reales Decretos-leyes.",
                asunto="Tramitación como Proyecto de Ley por el procedimiento de urgencia del "
                       "Real Decreto-ley 23/2026, de 8 de septiembre, por el que se adoptan medidas fiscales.",
                tot=[175, 175, 0, 0],
            ),
        ]
        titulos = build.titulos_votaciones(muestra)
        self.assertEqual(len(titulos), 3)
        self.assertEqual(len(set(titulos.values())), 3)

        t1 = titulos[build.pagina_votacion(muestra[0])]
        self.assertTrue(t1.startswith("PNL PP:"))
        self.assertIn("(30-09-2026, rechazada)", t1)
        self.assertTrue(t1.endswith(" | La Tercera Cámara"))
        self.assertLessEqual(len(t1), build.TITULO_VOTACION_TOPE)

        t2 = titulos[build.pagina_votacion(muestra[1])]
        self.assertTrue(t2.startswith("RDL 14/2026"))
        self.assertIn("(30-09-2026, aprobada)", t2)
        self.assertLessEqual(len(t2), build.TITULO_VOTACION_TOPE)

        t3 = titulos[build.pagina_votacion(muestra[2])]
        self.assertTrue(t3.startswith("Trámite RDL 23/2026"))
        self.assertIn("(30-09-2026, empate)", t3)
        self.assertLessEqual(len(t3), build.TITULO_VOTACION_TOPE)

    def test_colisiones_mismo_asunto_anaden_numero_votacion(self):
        asunto_largo = (
            "Proyecto de Ley por la que se modifican el Texto Refundido de la Ley General "
            "de derechos de las personas con discapacidad y de su inclusión social."
        )
        lote = [
            _vot(fecha="2026-07-14", s=192, n=i, asunto=asunto_largo,
                 sub="Enmiendas presentadas.", tot=[171, 178, 0, 1])
            for i in range(1, 50)
        ]
        titulos = build.titulos_votaciones(lote)
        valores = list(titulos.values())
        self.assertEqual(len(valores), 49)
        self.assertEqual(len(set(valores)), 49)
        for d in lote:
            t = titulos[build.pagina_votacion(d)]
            self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE)
            self.assertIn(f"v.{d['n']}, 14-07-2026, rechazada)", t)
            self.assertNotIn("…", t)
            self.assertEqual(t.count("("), t.count(")"))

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
                asunto="Moción consecuencia de interpelación urgente del Grupo Parlamentario VOX, "
                       "sobre las medidas que va a tomar el Gobierno para garantizar la correcta educación.",
                tot=[33, 176, 138, 3],
            ),
            "2026-07-14-v192-45": _vot(
                fecha="2026-07-14", s=192, n=45,
                asunto=asunto_rep, sub="Enmiendas presentadas.", tot=[171, 178, 0, 1],
            ),
            "2026-07-14-v192-46": _vot(
                fecha="2026-07-14", s=192, n=46,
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
            self.assertIn(f"{build.SITE_URL}votaciones/2026-07-14-v192-46.html", urls)

            htmls = sorted(vot_dir.glob("*.html"))
            self.assertEqual(len(htmls), 7)
            titulos_vistos = []
            for f in htmls:
                txt = f.read_text(encoding="utf-8")
                m_t = re.search(r"<title>([^<]+)</title>", txt)
                m_og = re.search(r'<meta property="og:title" content="([^"]+)"', txt)
                m_tw = re.search(r'<meta name="twitter:title" content="([^"]+)"', txt)
                self.assertIsNotNone(m_t, f"Sin <title> en {f.name}")
                self.assertIsNotNone(m_og, f"Sin og:title en {f.name}")
                self.assertIsNotNone(m_tw, f"Sin twitter:title en {f.name}")
                t = html.unescape(m_t.group(1))
                self.assertEqual(t, html.unescape(m_og.group(1)))
                self.assertEqual(t, html.unescape(m_tw.group(1)))
                self.assertLessEqual(len(t), build.TITULO_VOTACION_TOPE, f"{f.name}: {t!r} ({len(t)})")
                self.assertNotIn("…", t)
                self.assertNotRegex(m_t.group(1), r"&[a-zA-Z0-9#]+(?!;)")
                titulos_vistos.append(t)

            self.assertEqual(len(titulos_vistos), len(set(titulos_vistos)))

    def test_snapshot_real_si_existe(self):
        import json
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


if __name__ == "__main__":
    unittest.main()
