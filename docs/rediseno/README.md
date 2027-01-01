# Rediseño «Sala y diario»: inventario de partida

Línea base del rediseño integral «Sala y diario» (fase 0). Sirve para
comprobar, en cada fase, que no se pierde ninguna ruta pública, ningún
`title` ni ningún `canonical`, y que ninguna página indexable sale de los
sitemaps o pasa a `noindex`.

## De dónde sale

- Código: `rediseno/fase-0-inventario` en `c06c62f80ef58c1a17cb7de32d0c0d1fd80f46c0`, con `main` incorporado hasta `b0508ad1` (#152 «Publicar: desplegar solo desde main y vista previa sin coste»). La rama de integración `rediseno/sala-y-diario` partió de `6301523a` (#150 «Portada: puerta de entrada a lo que la gente busca»).
- Datos: rama `datos` en `5feae584513edd482e64692322fa8a0a943fea64`. Línea base regenerada el 31-12-2026 tras incorporar `main`; el mismo commit figura en `origen.datos_commit` de `inventario-base-resumen.json`.
- Generación: `python3 build.py --render --sin-red --sitio-completo` y después `python3 tools/montar_sitio.py`, que deja en `_site/` solo lo publicable (`tools/publicables.txt`). El inventario se lee de `_site/`.

## Ficheros

- `inventario-base.csv`: una fila por ruta HTML publicada, ordenadas por ruta. Columnas:
  - `ruta`: ruta pública (`/`, `/normas/`, `/normas/BOE-A-….html`…).
  - `familia`: grupo de páginas. Es la primera carpeta de la ruta; `portada` para `/`, `raiz` para los HTML sueltos de la raíz y `error` para `/404.html`.
  - `title`, `canonical`, `description`: tal como aparecen en el HTML (vacío si no existen).
  - `jsonld`: tipos de datos estructurados (`@type`, incluidos los anidados y los de `@graph`), sin repetir, ordenados y separados por `|`.
  - `noindex`: `1` si un `<meta name="robots">` o `googlebot` lleva `noindex`.
  - `sitemaps`: sitemaps que incluyen la ruta, separados por `|`.
  - `enlaces_internos`: número de `<a href>` que apuntan al propio sitio (rutas relativas, absolutas de `terceracamara.es` y fragmentos de la misma página). No cuentan los enlaces externos, `mailto:` ni las anclas `<a name>`.
- `inventario-base-resumen.json`: totales, recuento por familia, lista de sitemaps con su número de URL y, en `origen`, los commits de datos y de código usados.
- `cambios-justificados.json`: cambios aceptados respecto a la base, cada uno con su motivo. Empieza vacío.

Tres ficheros HTML publicados no son páginas: los fragmentos `/datos/ultimas-votaciones.html` y `/datos/votaciones-banner.html`, y la verificación de Google `/googlec4619d97b763e0b5.html`. Se incluyen porque se publican, pero no tienen `title` ni `canonical`.

## Totales de la línea base

| Familia | Rutas | En sitemap | noindex | Enlaces internos |
|---|---:|---:|---:|---:|
| normas | 4872 | 4872 | 0 | 307697 |
| personas | 2018 | 2018 | 0 | 97349 |
| tramitacion | 550 | 550 | 0 | 27206 |
| empleo | 525 | 475 | 50 | 26525 |
| votaciones | 427 | 427 | 0 | 22529 |
| diputados | 413 | 413 | 0 | 33757 |
| ediciones | 332 | 332 | 0 | 24117 |
| sesiones | 69 | 69 | 0 | 4353 |
| elecciones | 54 | 53 | 1 | 3298 |
| provincias | 54 | 54 | 0 | 3246 |
| semana | 53 | 53 | 0 | 5182 |
| nombramientos | 27 | 27 | 0 | 2772 |
| temas | 18 | 18 | 0 | 3414 |
| rankings | 9 | 9 | 0 | 1974 |
| raiz | 3 | 2 | 0 | 89 |
| datos | 2 | 0 | 0 | 11 |
| portada, buscar, correcciones, investidura, mapa, pensiones, plazos, seguimiento, seguir | 1 cada una | 1 cada una | 0 | — |
| error (`/404.html`) | 1 | 0 | 1 | 54 |
| **Total** | **9473** | **9418** | **52** | **567608** |

Sitemaps: 22 ficheros. `sitemap.xml` es el índice y enlaza los otros 21. Los 21 sitemaps de URL suman 9418 URL, todas distintas.

## Comparar una versión nueva

```bash
python3 build.py --render --sin-red --sitio-completo
python3 tools/montar_sitio.py
python3 tools/comparar_inventario.py comparar --sitio _site
```

`comparar` genera el inventario de `_site/` y lo contrasta con `inventario-base.csv`. Sale con código 1 si, sin justificación:

- falta una ruta de la base;
- cambia o desaparece el `title` o el `canonical` de una ruta;
- una ruta que estaba en algún sitemap deja de estar en todos;
- una ruta pasa a `noindex`.

Las rutas nuevas, los cambios de meta description o de tipos JSON-LD y las bajadas de enlaces internos se muestran como avisos. Con `--estricto`, una bajada de enlaces internos (de una página o del total) también hace fallar. `--base`, `--justificados` e `--inventario` permiten usar otros ficheros; `generar --salida` escribe un inventario nuevo. Al regenerar la base se indican `--datos-commit` y `--codigo-commit` con los SHA completos.

Para justificar un cambio, se añade una entrada con motivo a `cambios-justificados.json`:

```json
{"cambios": [
  {"ruta": "/ejemplo/", "campo": "title", "motivo": "Motivo del cambio", "despues": "Título nuevo previsto"}
]}
```

`campo` es `ruta` (ruta perdida), `title`, `canonical`, `sitemap` o `noindex`. `despues` es opcional: si aparece, la justificación solo vale si el valor nuevo coincide.

## Limitación: la base depende de los datos

La portada, las ediciones y otras páginas cambian de `title` o `description` con cada edición del BOE, y cada día se añaden rutas. Si la versión comparada se genera con datos más nuevos que `5feae584`, aparecerán cambios que no vienen del rediseño. Lo más fiable es comparar con un render hecho con los mismos datos que la base, y regenerar la base solo al incorporar `main`, dejando cada vez una entrada en el diario.

## Decisiones de Dirección (2026-12-31)

- **Línea base:** se compara con renders generados desde el mismo commit de la rama `datos`. La línea base solo se regenera al incorporar `main`, y cada regeneración se anota en `docs/DIARIO.md`. El commit de datos queda en `inventario-base-resumen.json` y en `docs/rediseno/README.md`.
- **Categorías de los filtros:** confirmado por el responsable el 01-01-2027: se usan las categorías que ya tiene el sitio, sin correspondencias inventadas.
- **Territorio:** solo se muestra cuando `provincias.py` lo determina sin ambigüedad; en caso contrario, se omite.
- **Butacas del hemiciclo:** asignación determinista con `orden_hemiciclo()`, agrupada por grupo parlamentario, con una nota visible y accesible que explique que la colocación es ilustrativa por grupo y no es el asiento real.
- **Prototipo:** no se incorpora al repositorio. Solo entran los recursos optimizados que usa el sitio, con una nota de su procedencia en `docs/rediseno/`.
- **Recursos optimizados:** documentados en `docs/rediseno/recursos.md` (fuentes WOFF2 y avisos SIL OFL 1.1 en `assets/fuentes/`, sin Google Fonts).

## Decisiones visuales cerradas del responsable (2027-01-01)

1. **Modo oscuro:** dirección artística propia en antracita cálida (nunca negro azulado), manteniendo el naranja de marca (`#F3501D`). El hemiciclo llevará versión o tratamiento oscuro específico, nunca un filtro CSS.
2. **Bloques actuales de portada:** cifras clave, «Pensiones 2027», «Lo más consultado», banda de legislatura, decretos-ley y diputados destacados se integran de forma orgánica en la composición (columnas laterales, franjas informativas y jerarquía editorial), nunca apilados como bloques sueltos al final.
3. **Barra inferior fija en móvil:** se conserva, rediseñada con el nuevo sistema.
4. **Sistema de diseño común para todo el sitio:** tipografía, cabecera, componentes, espaciado, botones, formularios, tablas y estados interactivos (`hover`, `focus`, `active`, `disabled`), desplegado por fases según el plan.
5. **Categorías de los filtros:** las ya existentes en nuestros datos, sin correspondencias inventadas.
6. **Contraste y enlaces:** texto activo pequeño en `#AD3510`; sin subrayado en titulares ni navegación (con respuesta visual clara al interactuar); enlaces dentro de texto corrido inconfundibles, con foco de teclado siempre visible.
