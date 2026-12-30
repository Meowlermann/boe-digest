"""Títulos y descripciones de /normas/ que dicen la materia. Sin red."""
import json
import pathlib
import re
import sys
import unittest

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import build  # noqa: E402
import referencias_boe as rb  # noqa: E402
import titulos_norma as tn  # noqa: E402

RDL_42 = ("Real Decreto-ley 42/2026, de 24 de noviembre, por el que se modifican el texto refundido "
          "de la Ley del Estatuto de los Trabajadores, aprobado por el Real Decreto Legislativo 2/2015, "
          "de 23 de octubre, y el texto refundido de la Ley del Estatuto Básico del Empleado Público, "
          "aprobado por el Real Decreto Legislativo 5/2015, de 30 de octubre, en materia de adaptación "
          "y reducción de jornada, de permisos por duelo en caso de fallecimiento, de prestación de "
          "ayuda para morir y de nacimiento y cuidado del menor.")

EN_MATERIA = [
    "Resolución de 23 de diciembre de 2025, de la Secretaría General Técnica, por la que se publica el Convenio entre la Secretaría de Estado de Seguridad y el Ayuntamiento de Bargas, en materia de seguridad.",
    "Ley 6/2025, de 11 de diciembre, de Medidas Urgentes en materia de Vivienda, Suelo y Urbanismo.",
    "Decreto-ley 8/2025, de 5 de diciembre, del Gobierno de Aragón, por el que se aprueban medidas urgentes en materia de retribuciones en el ámbito del sector público de la Comunidad Autónoma de Aragón.",
    "Real Decreto-ley 3/2026, de 3 de febrero, para la revalorización de las pensiones públicas y otras medidas urgentes en materia de Seguridad Social.",
    "Real Decreto 69/2026, de 4 de febrero, por el que se regulan aspectos organizativos en materia de bienestar y protección de los animales mantenidos con fines agrarios y para la acuicultura.",
    "Resolución de 28 de enero de 2026, de la Dirección General del Patrimonio del Estado, por la que se publica el Convenio con la Ciudad de Ceuta, en materia de contratación pública.",
]


RDL_46 = ("Real Decreto-ley 46/2026, de 15 de diciembre, para la revalorización de las pensiones públicas "
          "y otras medidas urgentes en materia de Seguridad Social.")


class Titulos(unittest.TestCase):
    def test_materia_primero_y_numero_al_final(self):
        self.assertEqual(tn.titulo_base(RDL_42), "Adaptación y reducción de jornada (RDL 42/2026)")
        self.assertEqual(tn.titulo_base(RDL_46), "Revalorización de las pensiones públicas (RDL 46/2026)")

    def test_en_materia_de(self):
        esperado = ["seguridad", "Vivienda, Suelo y Urbanismo", "Retribuciones",
                    "Revalorización de las pensiones públicas", "Bienestar y protección",
                    "contratación pública"]
        for titulo, frag in zip(EN_MATERIA, esperado):
            t = tn.titulo_base(titulo)
            self.assertIn(frag.lower(), t.lower(), titulo)
            self.assertNotIn("…", t)
            self.assertLessEqual(len(t), 60)

    def test_cabecera_tipo_y_numero(self):
        self.assertEqual(tn.cabecera(RDL_42)[0], "Real Decreto-ley 42/2026")
        self.assertEqual(tn.cabecera("Orden PJC/158/2026, de 24 de febrero, por la que se manda expedir algo.")[0],
                         "Orden PJC/158/2026")
        self.assertEqual(tn.cabecera("Resolución 420/38185/2026, de 30 de marzo, de la Secretaría General Técnica, por la que se publica el Convenio.")[0],
                         "Resolución 420/38185/2026")
        self.assertEqual(
            tn.cabecera("Ley del Principado de Asturias 7/2026, de 15 de octubre, para la erradicación.")[0],
            "Ley del Principado de Asturias 7/2026")
        self.assertEqual(tn.titulo_base(
            "Ley del Principado de Asturias 7/2026, de 15 de octubre, para la erradicación de la discriminación."
        ), "Erradicación de la discriminación (Ley 7/2026)")

    def test_tabla_de_abreviaturas(self):
        casos = {
            "Real Decreto-ley 42/2026": "RDL 42/2026",
            "Real Decreto 1106/2026": "RD 1106/2026",
            "Real Decreto Legislativo 2/2015": "RDLeg 2/2015",
            "Ley 5/2026": "Ley 5/2026",
            "Ley Orgánica 1/2026": "LO 1/2026",
            "Orden SND/1562/2025": "Orden SND/1562/2025",
            "Decreto-ley 8/2025": "DL 8/2025",
            "Resolución 420/38185/2026": "Res. 420/38185/2026",
        }
        docs = (RAIZ / "docs" / "DECISIONES.md").read_text(encoding="utf-8")
        for oficial, corto in casos.items():
            t = tn.titulo_base(f"{oficial}, de 4 de febrero, por la que se regula la vivienda.")
            self.assertEqual(t, f"Vivienda ({corto})")
        for largo, corto in tn.ABREVIATURAS.items():
            self.assertIn(f"| {largo} | {corto} |", docs)

    def test_resolucion_sin_numero(self):
        t = tn.titulo_base("Resolución de 2 de diciembre de 2026, de la Subsecretaría, por la que se publica el Convenio con la Fundación Amigos del Museo del Prado.")
        self.assertEqual(t, "Convenio con la Fundación Amigos del Museo del Prado")

    def test_marca_solo_si_cabe(self):
        t = tn.titulos_finales({
            "BOE-A-2026-1": ("Real Decreto 1/2026, de 4 de febrero, en materia de vivienda.", ""),
            "BOE-A-2026-2": (RDL_42, ""),
        }, curated={})
        self.assertEqual(t["BOE-A-2026-1"], "Vivienda (RD 1/2026) | La Tercera Cámara")
        self.assertEqual(t["BOE-A-2026-2"], "Adaptación y reducción de jornada (RDL 42/2026)")

    def test_no_parte_por_sobre_interno(self):
        t = ("Resolución de 17 de diciembre de 2025, de la Dirección General de Seguridad Jurídica y Fe Pública, "
             "en el recurso interpuesto contra la negativa del registrador de la propiedad de Mula a inscribir "
             "la constitución de un derecho de arrendamiento sobre parte de finca, previa aceptación.")
        d = tn.descripcion(t, "")
        self.assertTrue(d.startswith("Recurso interpuesto contra la negativa del registrador de la propiedad de Mula"), d)
        self.assertTrue(d.endswith("."), d)

    def test_crea_y_regula(self):
        t = tn.titulo_base("Real Decreto 589/2026, de 15 de julio, por el que se crea y regula el Comité Organizador de «España País Invitado en la Hannover Messe 2027».")
        self.assertEqual(t, "Crea y regula el Comité Organizador (RD 589/2026)")

    def test_correccion_de_errores_toma_la_norma_corregida(self):
        t = tn.titulo_base("Resolución de 17 de marzo de 2026, de la Dirección General de Seguridad Jurídica y Fe Pública, por la que se corrigen errores en la de 12 de febrero de 2026, por la que se inscribe en el Registro de Fundaciones la Fundación Colegios Franciscanos Tor.")
        self.assertTrue(t.startswith("Inscribe en el Registro"), t)
        self.assertFalse(tn.colgado(t), t)

    def test_disposicion_sin_conector_habitual_no_parte_palabras(self):
        oficial = ("Resolución de 19 de mayo de 2026, de la Dirección General de Seguridad Jurídica y Fe Pública, "
                   "referida a los modelos para la presentación en el Registro Mercantil de las cuentas anuales "
                   "de los sujetos obligados a su publicación.")
        self.assertEqual(tn.titulo_base(oficial), "Modelos para la presentación en el Registro Mercantil")
        self.assertTrue(tn.descripcion(oficial, "").startswith("Modelos para la presentación"))


class Limites(unittest.TestCase):
    def muestras(self):
        return EN_MATERIA + [
            RDL_42, RDL_46,
            "Real Decreto 1106/2026, de 1 de diciembre, en materia de permisos laborales, de vacaciones anuales y de protección de los menores durante las jornadas de trabajo intensivo en verano.",
            "Ley 5/2026, de 1 de diciembre, de medidas para la protección del consumidor, la transparencia de los precios, la conservación de los bosques y la pesca sostenible en aguas interiores.",
            "Orden PJC/1/2026, de 2 de enero, por la que se publica el Acuerdo del Consejo de Ministros de 24 de noviembre de 2026, sobre las competencias de la Agencia Estatal Boletín Oficial del Estado.",
            "Resolución 420/38017/2026, de 13 de enero, de la Secretaría General Técnica, por la que se publica la segunda Adenda de modificación del Convenio con la Comunidad de Madrid, en materia de asistencia sanitaria y para la realización de determinadas actuaciones.",
        ]

    def test_longitud_maxima_contandolo_todo(self):
        normas = {f"BOE-A-2026-{10000+i}": (o, "") for i, o in enumerate(self.muestras() * 2)}
        for ref, t in tn.titulos_finales(normas, curated={}).items():
            self.assertLessEqual(len(t), 60, t)
            d = tn.descripcion(normas[ref][0], "Datos clave: entra en vigor al día siguiente de publicarse; plazo de cinco días.")
            self.assertLessEqual(len(d), 155, d)
            self.assertTrue(d.endswith("."), d)

    def test_corta_en_limite_de_segmento(self):
        elems = ["adaptación y reducción de jornada", "permisos por duelo en caso de fallecimiento",
                 "prestación de ayuda para morir", "nacimiento y cuidado del menor"]
        self.assertEqual(tn.enumeracion_materia(tn.materia_en_materia(RDL_42)), elems)
        dos = ("Real Decreto-ley 1/2026, de 2 de enero, en materia de vivienda protegida, "
               "de alquiler de temporada, de rehabilitación energética de edificios y de urbanismo municipal.")
        self.assertEqual(tn.titulo_base(dos), "Vivienda protegida y alquiler de temporada (RDL 1/2026)")
        self.assertEqual(
            tn.recortar_segmentos("vivienda protegida, alquiler de temporada, urbanismo municipal", 44,
                                  ["vivienda protegida", "alquiler de temporada", "urbanismo municipal"]),
            "Vivienda protegida y alquiler de temporada".lower())
        largo = ("Real Decreto 2/2026, de 2 de enero, en materia de "
                 + ", de ".join(elems + ["protección de los trabajadores autónomos", "seguridad y salud laboral"]))
        d = tn.descripcion(largo, "")
        self.assertLessEqual(len(d), 155)
        self.assertTrue(d.endswith("."))
        self.assertNotIn("…", d)

    def test_descripcion_no_corta_la_enumeracion_a_medias(self):
        elems = [f"materia{n} de protección" for n in range(20)]
        oficial = "Ley 1/2026, de 2 de enero, en materia de " + ", ".join(elems) + "."
        d = tn.descripcion(oficial, "")
        self.assertLessEqual(len(d), 155)
        partes = re.split(r",\s+|\s+y\s+", d.rstrip(".").lower())
        self.assertEqual(partes, elems[:len(partes)])

    def test_quita_preposiciones_iniciales(self):
        oficial = "Real Decreto 3/2026, de 2 de enero, en materia de de permisos laborales."
        self.assertEqual(tn.titulo_base(oficial), "Permisos laborales (RD 3/2026)")
        self.assertEqual(tn.sin_inicio(", de permisos laborales"), "permisos laborales")
        for o in self.muestras():
            for t in (tn.titulo_base(o), tn.descripcion(o, "")):
                self.assertNotRegex(t.lower(), r"^(?:[,;]|(?:de|del|y)\s)", t)

    def test_no_quedan_preposiciones_colgando(self):
        normas = {f"BOE-A-2026-{10000+i}": (o, "") for i, o in enumerate(self.muestras() * 2)}
        finales = tn.titulos_finales(normas, curated={})
        for ref, (o, _) in normas.items():
            t = finales[ref].removesuffix(tn.MARCA)
            sufs = [tn.sufijo_norma(o), ref, f"{tn.sufijo_norma(o)} · {ref}"] + tn._sufijos(o)
            for suf in sorted((x for x in sufs if x), key=len, reverse=True):
                if t.endswith(f" ({suf})"):
                    t = t[:-(len(suf) + 3)]
                    break
            self.assertFalse(tn.colgado(t), finales[ref])
            self.assertFalse(tn.colgado(tn.descripcion(o, "")), tn.descripcion(o, ""))
        for texto in ("Pensiones en materia", "Pensiones de", "Pensiones y", "Pensiones por la que"):
            self.assertTrue(tn.colgado(texto), texto)


class Descripciones(unittest.TestCase):
    def test_rdl_42_incluye_todas_las_materias(self):
        d = tn.descripcion(RDL_42, build.frase_datos_clave({
            "vigor": "el día siguiente al de su publicación en el «Boletín Oficial del Estado»",
            "aplica_desde": "1 de marzo de 2027"}))
        self.assertEqual(d, "Adaptación y reducción de jornada, permisos por duelo en caso de fallecimiento, "
                            "prestación de ayuda para morir y nacimiento y cuidado del menor.")
        self.assertLessEqual(len(d), 155)

    def test_objeto_sin_datos_clave(self):
        oficial = ("Orden SND/1562/2025, de 22 de diciembre, por la que se regula la composición, funciones "
                   "y régimen de funcionamiento del Comité.")
        d = tn.descripcion(oficial, "Datos clave: entra en vigor al día siguiente de publicarse.")
        self.assertTrue(d.startswith("Regula la composición"), d)
        self.assertEqual(d, tn.descripcion(oficial))
        self.assertNotIn("Datos clave", d)
        self.assertLessEqual(len(d), 155)

    def test_26373_sin_importes_ni_cifras_sueltas(self):
        datos = {"desde": "1 de enero de 2027", "importe": "1.015.170.000,00 euros",
                 "plazo": "5 días"}
        d = tn.descripcion(RDL_46, build.frase_datos_clave(datos))
        self.assertEqual(d, "Revalorización de las pensiones públicas y otras medidas urgentes en materia de Seguridad Social.")
        self.assertNotRegex(d.lower(), r"datos clave|euros?|€|importe")
        self.assertNotRegex(d, r"\d")
        self.assertLessEqual(len(d), 155)
        self.assertTrue(d.endswith("."))
        for oficial in ("Resolución de 1 de diciembre de 2026, por la que se conceden ayudas a entidades locales.",
                        RDL_42, RDL_46):
            with self.subTest(oficial=oficial):
                actual = tn.descripcion(oficial, build.frase_datos_clave(datos))
                self.assertEqual(actual, tn.descripcion(oficial))
                self.assertNotRegex(actual.lower(), r"datos clave|euros|€")
                self.assertNotRegex(actual, r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d{2}|1 de enero de 2027|5 días")

    def test_descripciones_repetidas_se_desempatan(self):
        normas = {
            "BOE-A-2026-2548": (RDL_46.replace("46/2026", "40/2026"), ""),
            "BOE-A-2026-26373": (RDL_46, ""),
            "BOE-A-2026-24700": (RDL_42, ""),
        }
        finales = tn.descripciones_finales(normas)
        self.assertEqual(len(set(finales.values())), 3)
        for ref in ("BOE-A-2026-2548", "BOE-A-2026-26373"):
            self.assertTrue(finales[ref].endswith(f" ({ref})."), finales[ref])
            self.assertLessEqual(len(finales[ref]), 155)
        self.assertEqual(finales["BOE-A-2026-24700"], tn.descripcion(RDL_42))
        self.assertEqual(finales, tn.descripciones_finales(dict(reversed(list(normas.items())))))
        larga = tn.descripcion(RDL_42)
        par = tn.descripciones_finales({"BOE-A-2026-1": (RDL_42, ""), "BOE-A-2026-2": (RDL_42, "")})
        # Si el identificador no cabe, se recorta la materia en un límite de
        # segmento para que quepa: las dos descripciones quedan distintas.
        self.assertEqual(len(set(par.values())), 2)
        for ref, d in par.items():
            self.assertTrue(d.endswith(f" ({ref})."), d)
            self.assertLessEqual(len(d), 155)
            self.assertTrue(larga.startswith(d.split(" (BOE-A-")[0]), d)

    def test_ficha_renderizada_conserva_datos_clave_solo_en_la_pagina(self):
        import tempfile
        from unittest import mock
        dias = [
            {"id": "2026-12-15", "boe": {"stories": [{
                "ref": "BOE-A-2026-2548",
                "titulo_oficial": RDL_46.replace("46/2026", "40/2026"),
                "headline": "PENSIONES", "datos": {}}]}},
            {"id": "2026-12-16", "boe": {"stories": [{
                "ref": "BOE-A-2026-26373", "titulo_oficial": RDL_46,
                "headline": "PENSIONES",
                "datos": {"desde": "1 de enero de 2027", "importe": "1.015.170.000,00 euros"},
                "body": ["Datos clave: importe: 1.015.170.000,00 euros."]}]}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "data").mkdir()
            with mock.patch.object(build, "DATA_DIR", root / "data"), \
                 mock.patch.object(build, "NORMAS_DIR", root / "normas"), \
                 mock.patch.object(build, "_indice_normas", lambda *a, **k: None), \
                 mock.patch("requests.sessions.Session.request", side_effect=AssertionError("red prohibida en tests")):
                build.renderizar_normas([dias[1]], todos=[dias[1]])
                pagina = (root / "normas" / "BOE-A-2026-26373.html").read_text(encoding="utf-8")
                soup = BeautifulSoup(pagina, "html.parser")
                esperado = tn.descripcion(RDL_46)
                self.assertEqual(soup.find("meta", attrs={"name": "description"})["content"], esperado)
                for attrs in ({"property": "og:description"}, {"name": "twitter:description"}):
                    self.assertEqual(soup.find("meta", attrs=attrs)["content"], esperado)
                self.assertNotRegex(esperado.lower(), r"datos clave|euros|€")
                self.assertNotRegex(esperado, r"\d")
                body = soup.body.get_text(" ", strip=True)
                self.assertIn("Datos clave: importe: 1.015.170.000,00 euros.", body)

                # El desempate también ve las ediciones que no se repintan.
                build.renderizar_normas([dias[1]], todos=dias)
                soup = BeautifulSoup((root / "normas" / "BOE-A-2026-26373.html").read_text(encoding="utf-8"),
                                     "html.parser")
                d = soup.find("meta", attrs={"name": "description"})["content"]
                self.assertEqual(d, "Revalorización de las pensiones públicas y otras medidas urgentes "
                                    "en materia de Seguridad Social (BOE-A-2026-26373).")
                self.assertNotRegex(d.lower(), r"datos clave|euros|€")
                self.assertNotRegex(d.replace("(BOE-A-2026-26373)", ""), r"\d")
                self.assertLessEqual(len(d), 155)


class Encabezados(unittest.TestCase):
    def test_26373_muestra_el_titulo_completo(self):
        h = "PARA LA REVALORIZACIÓN DE LAS PENSIONES PÚBLICAS Y OTRAS MEDIDAS URGENTES EN MATERIA"
        self.assertEqual(tn.encabezado(h, RDL_46),
                         "PARA LA REVALORIZACIÓN DE LAS PENSIONES PÚBLICAS Y OTRAS MEDIDAS URGENTES EN MATERIA DE SEGURIDAD SOCIAL")

    def test_corta_con_puntos_suspensivos_si_no_se_puede_completar(self):
        h = "PROTECCIÓN DE LAS VIVIENDAS PROTEGIDAS, REHABILITACIÓN ENERGÉTICA DE LOS"
        nuevo = tn.encabezado(h, "")
        self.assertEqual(nuevo, "PROTECCIÓN DE LAS VIVIENDAS PROTEGIDAS, REHABILITACIÓN ENERGÉTICA…")
        self.assertFalse(tn.colgado(nuevo))

    def test_encabezado_correcto_no_cambia(self):
        h = "CAMBIA EL TEXTO REFUNDIDO DE LA LEY DEL ESTATUTO DE LOS TRABAJADORES"
        self.assertEqual(tn.encabezado(h, RDL_42), h)


class Desempate(unittest.TestCase):
    def test_titulos_repetidos_llevan_el_identificador(self):
        repetido = "Resolución de 2 de diciembre de 2026, de la Subsecretaría, por la que se publica el Convenio con el Ayuntamiento de Covaleda, para el desarrollo del programa."
        dias = [{"id": "2026-12-02", "boe": {"stories": [
            {"ref": "BOE-A-2026-1", "titulo_oficial": repetido},
            {"ref": "BOE-A-2026-2", "titulo_oficial": repetido},
            {"ref": "BOE-A-2026-3", "titulo_oficial": RDL_42},
        ]}}]
        t = build.titulos_seo_normas(dias, dias)
        self.assertIn("(BOE-A-2026-1)", t["BOE-A-2026-1"])
        self.assertIn("(BOE-A-2026-2)", t["BOE-A-2026-2"])
        self.assertNotIn("(BOE-A-2026-3)", t["BOE-A-2026-3"])
        self.assertEqual(len(set(t.values())), 3)
        for titulo in t.values():
            self.assertLessEqual(len(titulo), 60, titulo)


class Curated(unittest.TestCase):
    oficiales = {"BOE-A-2026-24700": RDL_42, "BOE-A-2026-26373": RDL_46}

    def test_solo_palabras_del_titulo_oficial(self):
        for ref, entrada in tn.cargar_curated().items():
            self.assertIn(ref, self.oficiales)
            oficial = self.oficiales[ref]
            self.assertEqual(set(entrada) - {"title", "description"}, set())
            for campo, valor in entrada.items():
                self.assertEqual(tn.palabras_ajenas(valor, oficial), [], (ref, campo))
            if entrada.get("title"):
                self.assertLessEqual(len(entrada["title"]), 60)
                self.assertTrue(entrada["title"].endswith(f"({tn.sufijo_norma(oficial)})"))

        # Si están los datos guardados, se contrasta también con ellos.
        for f in sorted((RAIZ / "data").glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if not isinstance(d, dict):
                continue
            for s in (d.get("boe") or {}).get("stories") or []:
                ref = s.get("ref") if isinstance(s, dict) else None
                if ref in self.oficiales:
                    self.assertEqual(build.titulo_oficial_de(s), self.oficiales[ref])

    def test_detecta_palabras_inventadas(self):
        self.assertEqual(tn.palabras_ajenas("Permisos por fallecimiento (RDL 42/2026)", RDL_42), [])
        self.assertEqual(tn.palabras_ajenas("Nuevos permisos por fallecimiento (RDL 42/2026)", RDL_42), ["nuevos"])

    def test_24700_conserva_fallecimiento(self):
        t = tn.titulos_finales({
            "BOE-A-2026-24700": (RDL_42, ""),
            "BOE-A-2026-26373": (RDL_46, ""),
        })
        self.assertIn("fallecimiento", t["BOE-A-2026-24700"])
        self.assertLessEqual(len(t["BOE-A-2026-24700"]), 60)
        self.assertTrue(t["BOE-A-2026-26373"].startswith("Revalorización de las pensiones públicas (RDL 46/2026)"))


class Materias(unittest.TestCase):
    def test_extrae_materias_del_analisis_html(self):
        fix = RAIZ / "tests" / "referencias_boe" / "BOE-A-2026-24700.html"
        r = rb.extraer(fix.read_bytes(), "BOE-A-2026-24700")
        self.assertEqual(r["materias"][:3], ["Estatuto de los Trabajadores", "Familia", "Funcionarios públicos"])
        self.assertIn("Trabajo", r["materias"])

    def test_linea_solo_si_hay_materias(self):
        self.assertEqual(build.linea_materias_boe({"ref": "BOE-A-2026-1"}), "")
        linea = build.linea_materias_boe({"materias_boe": ["Familia", "Trabajo"]})
        self.assertIn("Materias de la norma:", linea)
        self.assertIn("Familia · Trabajo", linea)
        self.assertEqual(build.linea_materias_boe({"referencias": {"anteriores": [], "posteriores": [], "materias": ["Sanidad"]}}).count("Sanidad"), 1)


if __name__ == "__main__":
    unittest.main()
