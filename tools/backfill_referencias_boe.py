#!/usr/bin/env python3
"""Rellena «referencias» en las normas ya guardadas. Manual, solo tras el OK
del mantenedor.

    python tools/backfill_referencias_boe.py --dry-run
    python tools/backfill_referencias_boe.py --limit 100

Solo cambia el campo «referencias» de las piezas de data/AAAA-MM-DD.json que
aún no lo tienen. Una norma sin referencias se guarda con dos listas vacías,
para no volver a descargarla. Los fallos se dejan pendientes. No hace git,
commits ni push: guardar los datos corresponde a publicar.yml.

Usa el XML oficial si robots.txt lo permite; si no, la página HTML oficial
buscar/doc.php, que contiene el mismo análisis.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import re
import sys
import tempfile

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import referencias_boe as rb  # noqa: E402

LIMITE_PREDETERMINADO = 100


def _escribir(ruta: pathlib.Path, dia: dict, salto_final: bool) -> None:
    texto = json.dumps(dia, ensure_ascii=False, indent=2) + ("\n" if salto_final else "")
    modo = ruta.stat().st_mode & 0o777
    fd, tmp = tempfile.mkstemp(prefix=f".{ruta.name}.", suffix=".tmp", dir=ruta.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        os.chmod(tmp, modo)
        os.replace(tmp, ruta)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def ejecutar(data_dir: pathlib.Path, limite: int = LIMITE_PREDETERMINADO,
             dry_run: bool = False, descargar=None, log=print) -> dict:
    if limite < 0:
        raise ValueError("--limit no puede ser negativo")
    data_dir = pathlib.Path(data_dir)
    if not data_dir.is_dir():
        raise ValueError(f"no existe la carpeta de datos: {data_dir}")
    res = {"pendientes": 0, "seleccionadas": 0, "completadas": 0,
           "errores": 0, "bloqueado": False}
    cache: dict[str, dict] = {}
    seleccion: set[str] = set()

    ficheros = [f for f in sorted(data_dir.glob("*.json"), reverse=True)
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f.name)]
    for f in ficheros:
        try:
            original = f.read_text(encoding="utf-8")
            dia = json.loads(original)
        except Exception as exc:  # noqa: BLE001
            res["errores"] += 1
            log(f"{f.name}: ilegible ({exc}); no se toca")
            continue
        boe = dia.get("boe") if isinstance(dia, dict) else None
        stories = (boe.get("stories") or []) if isinstance(boe, dict) else []
        cambiado = False
        try:
            for s in stories:
                if not isinstance(s, dict) or "referencias" in s:
                    continue
                ref = str(s.get("ref") or "").strip()
                if not rb.RE_BOE.fullmatch(ref):
                    continue
                res["pendientes"] += 1
                if ref not in seleccion:
                    if len(seleccion) >= limite or res["bloqueado"]:
                        continue
                    seleccion.add(ref)
                    res["seleccionadas"] += 1
                if dry_run:
                    continue
                if ref not in cache:
                    if res["bloqueado"]:
                        continue
                    if descargar is None:
                        descargar = rb.Descargador(log=log)
                    try:
                        cache[ref] = descargar(ref)
                    except rb.Bloqueo as exc:
                        res["errores"] += 1
                        res["bloqueado"] = True
                        log(f"{ref}: {exc}")
                        continue
                    except Exception as exc:  # noqa: BLE001
                        res["errores"] += 1
                        log(f"{ref}: error ({exc}); queda pendiente")
                        continue
                refs = copy.deepcopy(cache[ref])
                materias = refs.pop("materias", None) if isinstance(refs, dict) else None
                s["referencias"] = refs
                if isinstance(materias, list) and not isinstance(s.get("materias_boe"), list):
                    s["materias_boe"] = materias
                res["completadas"] += 1
                cambiado = True
        finally:
            if cambiado and not dry_run:
                _escribir(f, dia, original.endswith("\n"))

    if dry_run:
        log(f"simulación: {res['pendientes']} piezas pendientes; "
            f"{res['seleccionadas']} normas seleccionadas; sin red y sin escribir")
    else:
        log(f"referencias: {res['completadas']} piezas completadas; "
            f"{res['errores']} errores; {res['pendientes']} piezas pendientes al empezar")
    return res


def _no_negativo(v: str) -> int:
    try:
        n = int(v)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("debe ser un número entero") from exc
    if n < 0:
        raise argparse.ArgumentTypeError("debe ser cero o mayor")
    return n


def _pausa(v: str) -> float:
    try:
        n = float(v)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("debe ser un número") from exc
    if not n >= 1.0 or n == float("inf"):
        raise argparse.ArgumentTypeError("la pausa mínima es de 1 segundo")
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=pathlib.Path, default=RAIZ / "data",
                    help="carpeta con las ediciones (por defecto, data/)")
    ap.add_argument("--limit", type=_no_negativo, default=LIMITE_PREDETERMINADO,
                    help=f"máximo de normas por ejecución ({LIMITE_PREDETERMINADO}); 0 no procesa ninguna")
    ap.add_argument("--dry-run", action="store_true", help="cuenta lo pendiente sin red ni escritura")
    ap.add_argument("--pausa", type=_pausa, default=rb.PAUSA,
                    help=f"segundos entre peticiones, mínimo 1 ({rb.PAUSA})")
    args = ap.parse_args(argv)
    descargar = None if args.dry_run else rb.Descargador(pausa=args.pausa)
    try:
        res = ejecutar(args.data_dir, args.limit, args.dry_run, descargar)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 1 if res["errores"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
