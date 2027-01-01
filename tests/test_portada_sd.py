"""Pruebas deterministas de la portada «Sala y diario» (fase 3)."""

from __future__ import annotations

import json
import pathlib
import re
import tempfile
import unicodedata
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
        corto42 = portada_sd.titulo_panel_rdl(datos["decretos"][0])
        # Estos datos de prueba no traen titulo_corto: se muestra el título oficial completo.
        self.assertEqual(corto42, datos["decretos"][0]["titulo"])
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



    def test_enlaces_con_flecha_conservan_los_espacios(self):
        """Informe 102: «Ver qué votó cadadiputado» / «Todas lasvotaciones».

        Un enlace flex con texto suelto junto a un <span> pierde el espacio que los
        separa al pintarse. Cada enlace con flecha debe tener un único hijo (un
        elemento) o no ser flex; y su texto debe conservar los espacios."""
        frag = (
            '<p class="vt-ultimo">Último pleno con votaciones: <a class="vt-a" href="/votaciones/2026-09-30.html">'
            'miércoles, 30 de septiembre de 2026</a> · 20 votaciones.</p><ul class="vt-filas"></ul>'
            '<p class="vt-pie"><a class="vt-a" href="/votaciones/2026-09-30.html">Ver qué votó cada diputado&nbsp;→</a> · '
            '<a class="vt-a" href="/votaciones/">Todas las votaciones&nbsp;→</a></p>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "ultimas-votaciones.html").write_text(frag, encoding="utf-8")
            cortes = portada_sd.render_cortes_rail_sd(
                {"id": "2026-12-31"}, "ediciones/2026-12-31.html", "31 DIC.", datos_dir=d,
            )
        soup = BeautifulSoup(cortes, "html.parser")
        pie = soup.select_one(".vt-pie")
        textos = [" ".join(a.get_text("").replace("\xa0", " ").split()) for a in pie.find_all("a")]
        self.assertEqual(textos, ["Ver qué votó cada diputado →", "Todas las votaciones →"])
        # Las filas de votaciones no se envuelven: su maquetación no cambia.
        self.assertIsNone(soup.select_one(".vt-ultimo .sd-enlace-txt"))

        css = (RAIZ / "assets/sala-y-diario.css").read_text(encoding="utf-8")
        flex_pie = ".sd-portada .sd-vot-bloque .vt-pie a" in css
        self.assertTrue(flex_pie)
        enlaces = [a for a in soup.find_all("a") if "→" in a.get_text() or "›" in a.get_text()]
        self.assertGreaterEqual(len(enlaces), 3)
        for a in enlaces:
            hijos = [h for h in a.children if not (isinstance(h, str) and not h.strip())]
            mezcla = any(isinstance(h, str) for h in hijos) and any(not isinstance(h, str) for h in hijos)
            self.assertFalse(mezcla, f"texto suelto junto a un elemento en enlace flex: {a}")
            visible = " ".join(a.get_text("").replace("\xa0", " ").split())
            self.assertNotRegex(visible, r"\b(cadadiputado|lasvotaciones)\b")
            self.assertRegex(visible, r"\S\s+(→|›)$")

    def _panel_decretos(self):
        import decretos_ley as dl
        import glob
        dias = [json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
                for f in sorted(glob.glob(str(RAIZ / "data" / "202*.json")), reverse=True)]
        datos = dl.completar_con_ediciones(dl.cargar(), dias)
        h = portada_sd.render_decretos_sd(datos, {}, lambda u: "", lambda i: f"/normas/{i}.html")
        return datos, BeautifulSoup(h, "html.parser")

    def test_todos_los_rdl_del_panel_tienen_titulo_corto(self):
        datos, soup = self._panel_decretos()
        filas = soup.select("li.sd-dl-fila")
        self.assertEqual(len(filas), len(datos["decretos"]))
        self.assertGreaterEqual(len(filas), 36)
        curados = {r["numero"]: r for r in json.loads((RAIZ / "curated" / "decretos_ley.json").read_text(encoding="utf-8"))["decretos"]}
        por_oficial = {}
        for fila, r in zip(filas, sorted(datos["decretos"], key=lambda r: dl_clave(r["numero"]), reverse=True)):
            corto = " ".join(str(r.get("titulo_corto") or "").split())
            with self.subTest(rdl=r["numero"]):
                self.assertTrue(corto, f"{r['numero']} no tiene titulo_corto")
                mostrado = fila.select_one(".sd-dl-tit").get_text(" ", strip=True)
                num = r["numero"].split()[-1]
                self.assertEqual(mostrado, f"RDL {num}: {corto}")
                self._comprobar_longitud_titulo_corto(r["numero"], corto, r["titulo"])
                self.assertNotIn(corto.split()[0].lower(), {"para", "de", "por", "del"})
                self.assertNotIn("…", corto)
            por_oficial[r["numero"]] = corto
        self.assertEqual(len(por_oficial), len(filas))
        self.assertTrue(all(r.get("titulo_corto") for r in curados.values()))

    def _comprobar_longitud_titulo_corto(self, numero: str, corto: str, oficial: str):
        """Longitud del título corto, sin contar el prefijo «RDL n/2026: ».

        La regla general es de 60 a 110 caracteres. Se admiten menos de 60 solo
        cuando el asunto del propio título oficial tampoco llega a 60, como en
        el RDL 47/2026: alargarlo obligaría a añadir palabras o a repetir el tipo
        de norma. En ese caso, el título corto debe conservar el asunto completo.
        El asunto es lo que sigue a la fecha del título oficial, sin la
        preposición inicial y sin el punto final.
        """
        self.assertTrue(corto)
        self.assertLessEqual(len(corto), 110, f"{numero}: {len(corto)} caracteres")
        if len(corto) < 60:
            asunto = _asunto_oficial(oficial)
            self.assertLess(
                len(asunto), 60,
                f"{numero}: {len(corto)} caracteres, pero el asunto oficial tiene {len(asunto)}",
            )
            self.assertEqual(
                _normalizar(corto), _normalizar(asunto),
                f"{numero}: un título corto de menos de 60 caracteres debe recoger todo el asunto oficial",
            )

    def test_excepcion_de_longitud_solo_si_el_asunto_oficial_es_corto(self):
        oficial47 = ("Real Decreto-ley 47/2026, de 21 de diciembre, de medidas urgentes "
                     "en materia económica y empresarial.")
        self._comprobar_longitud_titulo_corto(
            "Real Decreto-ley 47/2026", "medidas urgentes en materia económica y empresarial", oficial47)
        oficial = ("Real Decreto-ley 21/2026, de 25 de agosto, de transparencia e integridad "
                   "de las actividades de los grupos de interés.")
        with self.assertRaises(AssertionError):
            self._comprobar_longitud_titulo_corto("Real Decreto-ley 21/2026", "transparencia", oficial)
        with self.assertRaises(AssertionError):
            self._comprobar_longitud_titulo_corto("Real Decreto-ley 47/2026", "medidas urgentes", oficial47)

    def test_ningun_titulo_corto_empieza_por_infinitivo(self):
        datos, _ = self._panel_decretos()
        for r in datos["decretos"]:
            corto = " ".join(str(r.get("titulo_corto") or "").split())
            with self.subTest(rdl=r["numero"]):
                self.assertTrue(corto)
                self.assertFalse(_empieza_por_infinitivo(corto), f"{r['numero']}: {corto}")
        for ejemplo in ("garantizar la prestación", "Establecer medidas", "reducir la jornada",
                        "adaptarse a cambios"):
            self.assertTrue(_empieza_por_infinitivo(ejemplo), ejemplo)
        for ejemplo in ("prestación del servicio público", "medidas urgentes", "adopta medidas"):
            self.assertFalse(_empieza_por_infinitivo(ejemplo), ejemplo)

    def test_derogados_y_nueva_aprobacion_con_fuente(self):
        import decretos_ley as dl
        datos, soup = self._panel_decretos()
        ordenados = sorted(datos["decretos"], key=lambda r: dl_clave(r["numero"]), reverse=True)
        filas = soup.select("li.sd-dl-fila")
        derogados = 0
        for fila, r in zip(filas, ordenados):
            texto, _ = dl.etiqueta(r)
            estado = fila.select_one(".dl-estado")
            with self.subTest(rdl=r["numero"]):
                if texto.startswith("Derogado"):
                    derogados += 1
                    self.assertIn("sd-dl-derogado", estado.get("class", []))
                    self.assertIn(texto, estado.get_text())
                    self.assertIsNotNone(estado.select_one(".sd-dl-cruz"))
                else:
                    self.assertNotIn("sd-dl-derogado", estado.get("class", []))
                nueva = r.get("nueva_aprobacion")
                if nueva:
                    self.assertTrue(nueva.get("fuente"))
                    self.assertTrue(nueva.get("url", "").startswith(
                        ("https://www.boe.es/diario_boe/txt.php?id=", "https://www.congreso.es/")))
                    self.assertEqual(fila.select_one(".sd-dl-nueva").get_text(strip=True), nueva["texto"])
                else:
                    self.assertIsNone(fila.select_one(".sd-dl-nueva"))
        self.assertGreaterEqual(derogados, 3)
        sin_fuente = dict(ordenados[0], nueva_aprobacion={"texto": "Nueva aprobación"})
        h = portada_sd.render_decretos_sd({"decretos": [sin_fuente]}, {}, lambda u: "", lambda i: "")
        self.assertNotIn("sd-dl-nueva", h)

    def test_palabras_clave_del_titulo_corto_estan_en_el_titulo_oficial(self):
        datos, _ = self._panel_decretos()
        for r in datos["decretos"]:
            corto = r.get("titulo_corto") or ""
            faltan = [w for w in _palabras_clave(corto) if not _aparece(w, r["titulo"])]
            with self.subTest(rdl=r["numero"]):
                self.assertEqual(faltan, [], f"{r['numero']}: {corto}")
        # Tolerancias: singular/plural y verbo frente a sustantivo.
        self.assertTrue(_aparece("modifica", "por el que se modifican el texto"))
        self.assertTrue(_aparece("modificación", "por el que se modifican el texto"))
        self.assertTrue(_aparece("revalorización", "para la revalorización de las pensiones"))
        self.assertFalse(_aparece("empresas", "de medidas urgentes en materia económica y empresarial"))

    def test_sin_titulo_corto_se_muestra_el_titulo_oficial_completo(self):
        r = {"numero": "Real Decreto-ley 47/2026",
             "titulo": "Real Decreto-ley 47/2026, de 21 de diciembre, de medidas urgentes en materia económica y empresarial."}
        self.assertEqual(portada_sd.titulo_panel_rdl(r), r["titulo"])
        self.assertEqual(portada_sd.titulo_panel_rdl(dict(r, titulo_corto="  ")), r["titulo"])
        self.assertEqual(portada_sd.titulo_panel_rdl(dict(r, titulo_corto="medidas urgentes en materia económica y empresarial")),
                         "RDL 47/2026: medidas urgentes en materia económica y empresarial")
        self.assertFalse(hasattr(portada_sd, "titulo_corto_rdl"))

    def test_nota_del_hemiciclo_de_la_portada(self):
        import tempfile as _t
        with _t.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "parlamento.json").write_text(json.dumps({"diputados": [
                {"n": "Diputado A", "s": "dip-a", "g": "PP", "c": "28", "iv": 5}]}), encoding="utf-8")
            (d / "hemiciclo.svg").write_text(
                '<svg class="hemiciclo" viewBox="0 0 720 386"><circle class="escano fuera-dp" data-d="dip-a" cx="10" cy="10" r="5" fill="#2b5fa8"/></svg>',
                encoding="utf-8")
            sala = portada_sd.render_sala_sd(d, {"cualquiera": True})
        nota = BeautifulSoup(sala, "html.parser").select_one(".sd-sala-nota").get_text()
        self.assertEqual(nota, "Archivo de la XV Legislatura. Cada punto es un escaño, con el color de su grupo parlamentario; la colocación es ilustrativa")
        self.assertNotIn("Diputación Permanente", sala)

    def test_leyenda_justo_debajo_del_hemiciclo_en_movil(self):
        css = (RAIZ / "assets/sala-y-diario.css").read_text(encoding="utf-8")
        bloque = css[css.index("Leyenda justo debajo del hemiciclo"):]
        bloque = bloque[:bloque.index("@media (min-width: 768px)", 10) if "@media (min-width: 768px)" in bloque[10:] else len(bloque)]
        self.assertIn("@media (max-width: 1039px)", css[css.index("Fase 3 v3"):])
        self.assertIn(".sd-portada .sd-sala-leyenda-bloque {\n    order: 2;", css)
        self.assertIn(".sd-portada .sd-lector-panel {\n    order: 3;", css)


if __name__ == "__main__":
    unittest.main()


def dl_clave(numero: str):
    import decretos_ley as dl
    return dl.clave(numero)


_VACIAS = set("""a al algo ante bajo con contra cual cuando de del desde donde durante e el ella ellas ellos en entre
era es esa ese eso esta este esto ha han hasta la las le les lo los mas me mi mis muy ni no nos o os otra otras otro
otros para pero por porque que se sea segun si sin sobre su sus te tras tu tus un una unas uno unos y ya como""".split())


def _normalizar(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _raices(palabra: str) -> set[str]:
    """Raíces candidatas: sin plural, sin marca de género y sin sufijo verbal o deverbal."""
    w = _normalizar(palabra)
    bases = {w}
    if len(w) > 4 and w.endswith("es") and w[-3] in "lrndzj":
        bases.add(w[:-2])
    if len(w) > 3 and w.endswith("s"):
        bases.add(w[:-1])
    salida = set()
    for b in bases:
        salida.add(b)
        if len(b) > 4 and b[-1] in "oa":
            b = b[:-1]
            salida.add(b)
        for suf in ("cion", "sion", "miento", "iendo", "ando", "ado", "ido", "ar", "er", "ir", "an", "en", "a", "e", "o"):
            if len(b) - len(suf) >= 4 and b.endswith(suf):
                raiz = b[: -len(suf)]
                salida.add(raiz)
                # «modificación» -> «modifica» -> «modific», como «modifica».
                if len(raiz) > 4 and raiz[-1] in "oa":
                    salida.add(raiz[:-1])
    return {x for x in salida if len(x) >= 4} or {_normalizar(palabra)}


def _palabras(t: str) -> list[str]:
    import re
    return re.findall(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", t)


def _palabras_clave(corto: str) -> list[str]:
    return [w for w in _palabras(corto) if _normalizar(w) not in _VACIAS and len(w) > 2]


def _aparece(palabra: str, oficial: str) -> bool:
    raices = _raices(palabra)
    return any(raices & _raices(w) for w in _palabras(oficial))

def _asunto_oficial(oficial: str) -> str:
    t = " ".join(str(oficial or "").split())
    m = re.match(
        r"Real Decreto-ley \d+/\d{4},\s*de \d{1,2} de [a-záéíóú]+(?: de \d{4})?,\s*(.*)",
        t, flags=re.I,
    )
    asunto = m.group(1) if m else t
    asunto = re.sub(r"^(?:por el que se |para |de |del |sobre )", "", asunto, flags=re.I)
    return asunto.rstrip(" .")


# Sustantivos que terminan como un infinitivo, por si encabezan un título futuro.
_NOMBRES_EN_R = {
    "hogar", "lugar", "bienestar", "presupuesto", "poder", "deber", "haber",
    "porvenir", "pesar", "taller", "mujer", "mar", "par", "pilar", "particular",
    "escolar", "familiar", "popular", "militar", "titular", "auxiliar",
}


def _empieza_por_infinitivo(corto: str) -> bool:
    m = re.match(r"[\s«\"'(¿¡]*([\wáéíóúüñ]+)", corto, flags=re.I)
    if not m:
        return False
    palabra = _normalizar(m.group(1))
    if palabra in _NOMBRES_EN_R:
        return False
    return bool(re.fullmatch(r"[a-z]+(?:ar|er|ir)(?:se|lo|la|los|las|le|les|nos)?", palabra)) and (
        bool(re.fullmatch(r"[a-z]+(?:ar|er|ir)", palabra))
        or bool(re.fullmatch(r"[a-z]+(?:ar|er|ir)(?:se|lo|la|los|las|le|les)", palabra))
    )
