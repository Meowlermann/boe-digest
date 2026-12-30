#!/usr/bin/env python3
"""Aviso no bloqueante: una PR no toca docs/DIARIO.md.

Lee de la entrada estándar la lista de ficheros cambiados, uno por línea.
Siempre termina con código 0. Solo biblioteca estándar.
"""
import sys

DIARIO = "docs/DIARIO.md"


def aviso(ficheros):
    """Devuelve el aviso si la lista no incluye el diario; si no, None."""
    lista = [f.strip() for f in ficheros if f.strip()]
    if DIARIO in lista:
        return None
    return ("::warning file=docs/DIARIO.md::Esta PR no toca docs/DIARIO.md. "
            "Añade o actualiza la entrada del día (ver docs/OPERACION.md).")


def main():
    mensaje = aviso(sys.stdin)
    print(mensaje if mensaje else "Diario: sin aviso.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
