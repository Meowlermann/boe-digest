# Diario del proyecto

## 2026-12-30

- Abierta la PR **«Pensiones 2027: cuánto suben, según el BOE»** (rama `temas/pensiones`), primera guía temática evergreen en `/pensiones/` sobre la plantilla reutilizable `temas.py` + `curated/temas/pensiones.json`.
- Datos 100 % literales del RDL 46/2026 (`BOE-A-2026-26373`, convalidado el 22-12-2026 por `BOE-A-2026-27038` según `referencias_boe`), con verificación determinista de cada cifra contra el texto oficial guardado en `curated/temas/fuentes/`.
- Se omiten expresamente el IMV, el día concreto de ingreso bancario y los prorrateos mensuales por no figurar en la norma.
- Enlazada desde portada y desde las fichas `/normas/` de pensiones; incluida en `sitemap-prioritario.xml` y en IndexNow.
- Pendiente: revisión de Cliente misterioso y fusión; futuras guías sobre la misma plantilla (permisos laborales, salario mínimo, cambios fiscales).
