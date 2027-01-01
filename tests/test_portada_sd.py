"""Pruebas deterministas de la portada «Sala y diario» (fase 3)."""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

from bs4 import BeautifulSoup

import portada_sd

RAIZ = pathlib.Path(__file__).resolve().parent.parent


class PortadaSalaYDiario(unittest.TestCase):
    def test_plantilla_tiene_estructura_sala_y_diario_y_seo(self):
        tpl = (RAIZ / "template.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(tpl, "html.parser")
        clases = soup.body.get("class", [])
        self.assertIn("portada", clases)
        self.assertIn("sd-portada", clases)
        self.assertNotIn("fonts.googleapis.com", tpl)
        self.assertIsNotNone(soup.select_one('link[rel="canonical"][href="https://terceracamara.es/"]'))
        self.assertIsNotNone(soup.select_one('meta[name="google-site-verification"]'))
        for marcador in (
            "__SSR_JSONLD__",
            "__SSR_SD_CABECERA__",
            "__SSR_SD_SALA__",
            "__SSR_SD_LECTOR__",
            "__SSR_SD_FRANJA__",
            "__SSR_SD_BOE__",
            "__SSR_SD_CORTES__",
            "__SSR_PIE_MATERIAS__",
            "__SSR_SD_TABBAR__",
        ):
            self.assertIn(marcador, tpl)

    def test_hemiciclo_nota_ilustrativa_y_modo_oscuro_sin_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "parlamento.json").write_text(
                json.dumps({"diputados": [{"n": "Diputado A", "s": "dip-a", "g": "PP", "c": "28", "iv": 5}]}),
                encoding="utf-8",
            )
            (d / "hemiciclo.svg").write_text(
                '<svg class="hemiciclo" viewBox="0 0 720 386"><circle class="escano" data-d="dip-a" cx="10" cy="10" r="5" fill="#2b5fa8"/></svg>',
                encoding="utf-8",
            )
            sala = portada_sd.render_sala_sd(d)
        self.assertIn("sd-hemi-svg", sala)
        self.assertIn("ilustrativa", sala.lower())
        css = (RAIZ / "assets" / "sala-y-diario.css").read_text(encoding="utf-8")
        self.assertNotIn("filter:", css)

    def test_lector_y_boe_no_duplican_piezas(self):
        dia = {
            "id": "2026-12-31",
            "boe": {
                "numero": "324",
                "stories": [
                    {"id": f"BOE-A-2026-{28000+i}", "boe_id": f"BOE-A-2026-{28000+i}",
                     "cat": "laboral" if i % 2 == 0 else "fiscal",
                     "headline": f"Disposición real número {i}", "what": f"Resumen {i}"}
                    for i in range(8)
                ],
            },
        }
        lector, mostradas = portada_sd.render_lector_sd(dia, "ediciones/2026-12-31.html", "31 DE DICIEMBRE DE 2026")
        boe = portada_sd.render_boe_detalle_sd(dia, "ediciones/2026-12-31.html", "31 de diciembre de 2026", mostradas)
        s_lec = BeautifulSoup(lector, "html.parser")
        s_boe = BeautifulSoup(boe, "html.parser")
        hrefs_lec = {a["href"] for a in s_lec.select("article a[href^='/normas/']")}
        hrefs_boe = {a["href"] for a in s_boe.select("article a[href^='/normas/']")}
        self.assertEqual(len(hrefs_lec), 3)
        self.assertTrue(hrefs_lec.isdisjoint(hrefs_boe))

    def test_filtros_solo_usan_categorias_presentes(self):
        dia = {
            "id": "2026-12-31",
            "boe": {
                "stories": [
                    {"boe_id": "BOE-A-2026-1", "cat": "laboral", "headline": "A"},
                    {"boe_id": "BOE-A-2026-2", "cat": "fiscal", "headline": "B"},
                ],
            },
        }
        boe = portada_sd.render_boe_detalle_sd(dia, "ediciones/2026-12-31.html", "31 de diciembre de 2026", set())
        self.assertIn("#cat-laboral", boe)
        self.assertIn("#cat-fiscal", boe)
        self.assertNotIn("#cat-vivienda", boe)


    def test_leyenda_y_barra_suman_todos_los_escanos_con_sus_colores(self):
        import congreso_datos as cd

        escanos = (6, 7, 26, 121, 9, 5, 7, 137, 32)
        fichas = []
        diputados = []
        for (largo, corto, slug, color), n in zip(cd.GRUPOS, escanos):
            for i in range(n):
                ident = f"{slug}-{i}"
                fichas.append({"grupo": largo, "natural": ident, "slug": ident})
                diputados.append({"s": ident, "n": ident, "g": corto, "gs": slug})
        orden = cd.orden_hemiciclo(fichas)
        svg = cd.hemiciclo_svg(orden)
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "parlamento.json").write_text(json.dumps({"diputados": diputados}), encoding="utf-8")
            (d / "hemiciclo.svg").write_text(svg, encoding="utf-8")
            soup = BeautifulSoup(portada_sd.render_sala_sd(d), "html.parser")

        dibujados = soup.select("svg.sd-hemi-svg circle.escano")
        leyenda = soup.select(".sd-g-leyenda li")
        barra = soup.select(".sd-g-barra .sd-g-seg")
        nombres = [li.select_one(".sd-g-nom").get_text(strip=True) for li in leyenda]
        self.assertEqual(nombres, [g[1] for g in cd.GRUPOS])
        self.assertEqual([int(li.select_one(".sd-g-num").get_text()) for li in leyenda], list(escanos))
        suma = sum(int(li.select_one(".sd-g-num").get_text()) for li in leyenda)
        self.assertEqual(suma, len(dibujados))
        self.assertEqual(suma, 350)
        self.assertEqual(len(barra), len(leyenda))
        self.assertEqual(sum(int(b["style"].split(";")[0].split(":")[1]) for b in barra), len(dibujados))

        por_diputado = {d["s"]: d["g"] for d in diputados}
        esperados = {}
        for c in dibujados:
            esperados.setdefault(por_diputado[c["data-d"]], set()).add(c["fill"])
        for li, b in zip(leyenda, barra):
            nombre = li.select_one(".sd-g-nom").get_text(strip=True)
            color = li.select_one(".sd-g-dot")["style"].split("background:")[1]
            self.assertEqual(esperados[nombre], {color})
            self.assertEqual(b["style"].split("background:")[1], color)

        # Los mismos datos reales, cuando estén renderizados, deben cuadrar.
        datos = RAIZ / "datos"
        if (datos / "hemiciclo.svg").is_file() and (datos / "parlamento.json").is_file():
            real = BeautifulSoup(portada_sd.render_sala_sd(datos), "html.parser")
            self.assertEqual(
                sum(int(x.get_text()) for x in real.select(".sd-g-leyenda .sd-g-num")),
                len(real.select("svg.sd-hemi-svg circle.escano")),
            )

    def test_titulares_de_portada_en_caja_de_oracion(self):
        dia = {"id": "2026-12-31", "boe": {"stories": [
            {"headline": "EL SEPE AYUDA A NAVARRA", "headline_caja": "El SEPE ayuda a Navarra"},
            {"headline": "ACUERDO CON NAVARRA", "titulo_oficial": "Convenio con Navarra."},
            {"headline": "SEGUNDO ACUERDO"},
            {"headline": "Titular que ya viene en caja normal"},
            {"headline": "EL BOE PUBLICA OTRA NORMA"},
        ]}}
        lector, mostradas = portada_sd.render_lector_sd(dia, "ediciones/2026-12-31.html", "31 DE DICIEMBRE")
        boe = portada_sd.render_boe_detalle_sd(dia, "ediciones/2026-12-31.html", "31 de diciembre", mostradas)
        a = BeautifulSoup(lector + boe, "html.parser")
        self.assertEqual(a.select_one(".sd-lead-h").get_text(), "El SEPE ayuda a Navarra")
        self.assertEqual([x.get_text() for x in a.select(".sd-sec-t")],
                         ["Acuerdo con Navarra", "Segundo acuerdo"])
        self.assertEqual([x.get_text() for x in a.select(".sd-boe-h")],
                         ["Titular que ya viene en caja normal", "El BOE publica otra norma"])
        self.assertEqual(dia["boe"]["stories"][1]["headline"], "ACUERDO CON NAVARRA")
        css = (RAIZ / "assets/sala-y-diario.css").read_text(encoding="utf-8")
        self.assertIn("text-transform: none;", css)
        self.assertNotIn(".sd-lead-h { text-transform: uppercase", css)

    def test_decretos_cortos_y_rango_fechas_en_llano(self):
        datos = {
            "decretos": [
                {
                    "numero": "Real Decreto-ley 42/2026",
                    "boe": "BOE núm. 293, de 25/11/2026",
                    "id_boe": "BOE-A-2026-25000",
                    "estado": "Convalidado",
                    "estado_campo": "Resultado tramitación",
                    "organo": "Pleno",
                    "expediente": "130/000099",
                    "titulo": (
                        "Real Decreto-ley 42/2026, de 24 de noviembre, por el que se modifican "
                        "el texto refundido de la Ley del Estatuto de los Trabajadores, aprobado por "
                        "el Real Decreto Legislativo 2/2015, de 23 de octubre, y el texto refundido de "
                        "la Ley del Estatuto Básico del Empleado Público, aprobado por el Real Decreto "
                        "Legislativo 5/2015, de 30 de octubre, en materia de permisos."
                    ),
                },
                {
                    "numero": "Real Decreto-ley 14/2026",
                    "boe": "BOE núm. 141, de 10/06/2026",
                    "id_boe": "BOE-A-2026-12516",
                    "estado": "Convalidado",
                    "estado_campo": "Resultado tramitación",
                    "organo": "Pleno",
                    "expediente": "130/000045",
                    "titulo": "Real Decreto-ley 14/2026, de 9 de junio, de medidas de promoción del transporte.",
                },
                {
                    "numero": "Real Decreto-ley 43/2026",
                    "boe": "BOE núm. 293, de 25/11/2026",
                    "id_boe": "BOE-A-2026-25001",
                    "estado": "Derogado",
                    "estado_campo": "Resultado tramitación",
                    "organo": "Pleno",
                    "expediente": "130/000100",
                    "titulo": "Real Decreto-ley 43/2026, de 24 de noviembre, de medidas tributarias.",
                },
                {
                    "numero": "Real Decreto-ley 44/2026",
                    "boe": "BOE núm. 293, de 25/11/2026",
                    "id_boe": "BOE-A-2026-25002",
                    "estado": "Convalidado",
                    "estado_campo": "Resultado tramitación",
                    "organo": "Pleno",
                    "expediente": "130/000101",
                    "titulo": "Real Decreto-ley 44/2026, de 24 de noviembre, de contratos de crédito.",
                },
            ]
        }
        h = portada_sd.render_decretos_sd(datos, {}, lambda u: "", lambda i: f"/normas/{i}.html")
        soup = BeautifulSoup(h, "html.parser")
        self.assertIn("del 10 de junio al 25 de noviembre de 2026", h)
        self.assertNotIn("Desde el 14/2026", h)
        visibles = soup.select(".sd-dl-panel > ul.dl-lista > li.sd-dl-fila")
        self.assertEqual(len(visibles), 3)
        self.assertIn("Los 1 anteriores", h)
        corto42 = portada_sd.titulo_corto_rdl(datos["decretos"][0]["numero"], datos["decretos"][0]["titulo"])
        self.assertTrue(corto42.startswith("RDL 42/2026: Estatuto de los Trabajadores y EBEP"))
        self.assertEqual(portada_sd.rango_fechas_decretos([{"numero": "Real Decreto-ley 1/2026"}]), "")

    def test_topes_diputados_consultado_flechas_y_sin_punto_suelto(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "parlamento.json").write_text(
                json.dumps({"diputados": [
                    {"n": f"Diputado {i}", "s": f"dip-{i}", "g": "PP", "c": "28", "iv": 50 - i}
                    for i in range(6)
                ]}),
                encoding="utf-8",
            )
            (d / "ultimas-votaciones.html").write_text(
                '<ul class="vt-filas"></ul><p class="vt-pie">'
                '<a class="vt-a" href="/votaciones/1.html">Ver qué votó cada diputado&nbsp;→</a> · '
                '<a class="vt-a" href="/votaciones/">Todas las votaciones&nbsp;→</a></p>',
                encoding="utf-8",
            )
            cortes = portada_sd.render_cortes_rail_sd(
                {"id": "2026-12-31"}, "ediciones/2026-12-31.html", "31 DIC.", datos_dir=d,
            )
        s_cor = BeautifulSoup(cortes, "html.parser")
        self.assertEqual(len(s_cor.select(".sd-dip-lista li")), 3)
        self.assertNotIn("·", s_cor.select_one(".vt-pie").get_text())
        self.assertIn("sd-no-partir", cortes)

        destacados = [
            {"titulo": f"Enlace {i}", "href": f"/x{i}/", "descripcion": "Desc"}
            for i in range(6)
        ]
        boe = portada_sd.render_boe_detalle_sd(
            {"id": "2026-12-31", "boe": {"stories": []}},
            "ediciones/2026-12-31.html",
            "31 de diciembre de 2026",
            set(),
            destacados=destacados,
        )
        s_boe = BeautifulSoup(boe, "html.parser")
        self.assertEqual(len(s_boe.select(".sd-cons-lista li")), 4)
        css = (RAIZ / "assets/sala-y-diario.css").read_text(encoding="utf-8")
        self.assertIn(".sd-portada .leg-corta", css)
        self.assertIn(".sd .sd-no-partir", css)


if __name__ == "__main__":
    unittest.main()
