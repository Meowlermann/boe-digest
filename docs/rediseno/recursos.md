# Recursos optimizados del rediseño «Sala y diario»

El prototipo de referencia queda fuera del repositorio. Solo entran aquí los
recursos optimizados que sirve la web, con su procedencia y licencia.

## Fuentes tipográficas (`assets/fuentes/`)

Convertidas en local de TrueType (`.ttf`) a WOFF2 (compresión Brotli nivel 11
con `fontTools`), conservando todos los glifos del español (`áéíóúüñÁÉÍÓÚÜÑ¿¡«»—–€·`)
y sin peticiones a `fonts.googleapis.com`.

| Fichero | Familia y peso | Licencia | Aviso OFL | Tamaño |
|---|---|---|---|---:|
| `Manrope-Regular.woff2` | Manrope 400 | SIL OFL 1.1 | `OFL-Manrope.txt` | 31 312 B |
| `Manrope-Bold.woff2` | Manrope 700 | SIL OFL 1.1 | `OFL-Manrope.txt` | 31 504 B |
| `Fraunces-Regular.woff2` | Fraunces 400 | SIL OFL 1.1 | `OFL-Fraunces.txt` | 30 988 B |
| `DMMono-Regular.woff2` | DM Mono 400 | SIL OFL 1.1 | `OFL-DMMono.txt` | 20 608 B |

- **Procedencia:** recursos tipográficos incluidos en el prototipo aprobado de
  «Sala y diario» (31-12-2026), originalmente de los repositorios públicos
  `googlefonts/manrope`, `undercasetype/Fraunces` y `googlefonts/dm-mono`.
- **Total:** 114 412 B (317 324 B en los `.ttf` de partida).

## Marca e iconos SVG

- `assets/marca-sd.svg` (252 B): símbolo oficial de tres láminas en `#F3501D`, extraído y optimizado desde el prototipo aprobado (`referencia/index.html`, `<symbol id="brand">`).
- Los iconos de navegación (lupa, información, plano, voto, libro, maletín, lista) y el símbolo de marca se incluyen en línea mediante `navegacion_sd.py` (`<svg><defs><symbol>…</symbol></defs></svg>`) sin peticiones extra.

## Imágenes del hemiciclo

Pendientes de la fase 4 (versiones WebP/AVIF optimizadas en claro y con
tratamiento específico para modo oscuro en antracita cálida).
