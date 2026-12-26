"""Extrae el JSON estático de los 9 cuerpos exclusivos de la RPT AGE (PR-E5).

Uso (actualización trimestral con el CSV oficial de datos.gob.es en local;
el CSV de ~100 MB NUNCA se sube al repositorio):

    python3 tools/extraer_rpt_age.py /ruta/al/rpt-pf-datosgob.csv

Solo incluye la lista cerrada de 9 cuerpos con código exclusivo comprobado
(Agr.cuer/cuer). Nunca procesa cuerpos generales (EX11, grupos dobles) ni
Policía Nacional, Guardia Civil o Fuerzas Armadas.
"""

from __future__ import annotations

import csv
import json
import pathlib
import sys
from decimal import Decimal

RAIZ = pathlib.Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "curated" / "rpt_cuerpos_age.json"

FUENTE = {
    "nombre": "Relación de Puestos de Trabajo de la Administración General del Estado (personal funcionario)",
    "organismo": "Portal de Transparencia / datos.gob.es",
    "url_pagina": "https://transparencia.gob.es/publicidad-activa/por-materias/organizacion-empleo/relaciones-puestos-trabajo",
    "url_catalogo": "https://datos.gob.es/es/catalogo/e05251701-relacion-de-puestos-de-trabajo-rpt-del-personal-funcionario-y-del-personal-laboral",
}

# Lista cerrada de 9 cuerpos exclusivos: (código RPT, nombre oficial, subgrupo, solo_espana)
CUERPOS = (
    ("0011-01", "Cuerpo Superior de Inspectores de Hacienda del Estado", "A1", False),
    ("0014-01", "Cuerpo Técnico de Hacienda", "A2", False),
    ("0001-01", "Carrera Diplomática", "A1", True),
    ("0902-02", "Cuerpo Superior de Técnicos de Instituciones Penitenciarias", "A1", False),
    ("0913-01", "Cuerpo Especial de Instituciones Penitenciarias", "A2", False),
    ("0921-01", "Cuerpo de Ayudantes de Instituciones Penitenciarias", "C1", False),
    ("0903-01", "Cuerpo de Abogados del Estado", "A1", False),
    ("1502-01", "Cuerpo Superior de Inspectores de Trabajo y Seguridad Social", "A1", False),
    ("0012-01", "Cuerpo Superior de Interventores y Auditores del Estado", "A1", False),
)


def _decimal(raw: str) -> Decimal:
    s = (raw or "").strip()
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    return Decimal(s).quantize(Decimal("0.01"))


def extraer(csv_path: pathlib.Path) -> dict:
    por_codigo: dict[str, list[dict]] = {c: [] for c, _, _, _ in CUERPOS}
    fechas: set[str] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            cod = (row.get("agr_cuer") or "").strip()
            if cod in por_codigo:
                por_codigo[cod].append(row)
                d = (row.get("date_data_part") or "").strip()
                if d:
                    fechas.add(d)

    if len(fechas) != 1:
        raise ValueError(f"Vigencia inesperada en el CSV: {sorted(fechas)}")
    vigencia_iso = next(iter(fechas))
    yyyy, mm, dd = vigencia_iso.split("-")
    vigencia_es = f"{dd}-{mm}-{yyyy}"

    cuerpos_out = {}
    for cod, nombre, subgrupo, solo_espana in CUERPOS:
        filas = por_codigo[cod]
        if not filas:
            raise ValueError(f"Sin filas en la RPT para {cod} ({nombre})")
        total_rpt = len(filas)
        if solo_espana:
            filas = [r for r in filas if (r.get("descripcion_pais") or "").strip().upper() == "ESPAÑA"]
            if not filas:
                raise ValueError(f"Sin filas en España para {cod} ({nombre})")
        grs = {(r.get("gr_sb") or "").strip() for r in filas}
        if grs != {subgrupo}:
            raise ValueError(f"{cod}: gr_sb {grs} no coincide con {subgrupo}")
        puestos = [(int((r.get("cod_nivel") or "").strip()), _decimal(r.get("c_especif") or "")) for r in filas]
        nivel_min = min(n for n, _ in puestos)
        en_min = [ce for n, ce in puestos if n == nivel_min]
        cuerpos_out[cod] = {
            "codigo": cod,
            "nombre": nombre,
            "subgrupo": subgrupo,
            "solo_espana": solo_espana,
            "puestos_total": total_rpt,
            "puestos_ambito": len(filas),
            "nivel_min": nivel_min,
            "puestos_nivel_min": len(en_min),
            "ce_min": f"{min(en_min):.2f}",
            "ce_max": f"{max(en_min):.2f}",
        }

    return {
        "vigencia": vigencia_es,
        "vigencia_iso": vigencia_iso,
        "fuente": FUENTE,
        "cuerpos": cuerpos_out,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Uso: python3 tools/extraer_rpt_age.py <ruta-csv-rpt>", file=sys.stderr)
        return 2
    datos = extraer(pathlib.Path(argv[1]))
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Escrito {SALIDA} ({len(datos['cuerpos'])} cuerpos, vigencia {datos['vigencia']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
