# Paleta y reglas de contraste del rediseño «Sala y diario»

Tokens definidos en `assets/sala-y-diario.css`. Todo texto normal debe alcanzar
al menos **4,5:1** (WCAG 2.1 AA), y los bordes de control e iconos informativos
al menos **3,0:1**.

## Combinaciones permitidas

### Modo claro

| Uso | Primer plano | Fondo | Contraste |
|---|---|---|---:|
| Texto principal sobre fondo / papel / sala | `#252722` | `#FAF9F4` / `#FBFAF6` / `#EAEAE3` | 14,31 / 14,44 / 12,48:1 |
| Texto secundario sobre fondo / papel / sala | `#61635C` | `#FAF9F4` / `#FBFAF6` / `#EAEAE3` | 5,78 / 5,83 / 5,04:1 |
| Separadores `/` sobre papel | `#6B6D65` | `#FBFAF6` | 5,03:1 |
| Enlaces, texto activo y foco sobre fondo / papel / sala | `#AD3510` | `#FAF9F4` / `#FBFAF6` / `#EAEAE3` | 6,05 / 6,10 / 5,28:1 |
| Enlaces y botones al pasar el puntero | `#8A280A` | `#FBFAF6` | 8,42:1 |
| Botón primario (texto sobre fondo) | `#FBFAF6` | `#AD3510` | 6,10:1 |
| Borde de control sobre papel (UI >= 3:1) | `#7A7C73` | `#FBFAF6` | 4,06:1 |

### Modo oscuro (antracita cálida, sin matiz azulado)

| Uso | Primer plano | Fondo | Contraste |
|---|---|---|---:|
| Texto principal sobre fondo / papel / sala | `#F2EFE7` | `#171614` / `#1F1E1B` / `#272521` | 15,74 / 14,51 / 13,31:1 |
| Texto secundario sobre fondo / papel / sala | `#B9B5A9` | `#171614` / `#1F1E1B` / `#272521` | 8,82 / 8,13 / 7,46:1 |
| Separadores `/` sobre papel / sala | `#9B978C` | `#1F1E1B` / `#272521` | 5,71 / 5,24:1 |
| Enlaces y texto activo sobre fondo / papel / sala | `#FF7B4E` | `#171614` / `#1F1E1B` / `#272521` | 7,06 / 6,51 / 5,97:1 |
| Enlaces al pasar el puntero sobre papel | `#FF9A75` | `#1F1E1B` | 8,04:1 |
| Botón primario (texto sobre fondo) | `#171614` | `#FF7B4E` | 7,06:1 |
| Foco visible sobre papel | `#FF8C61` | `#1F1E1B` | 7,28:1 |
| Borde de control sobre papel (UI >= 3:1) | `#858176` | `#1F1E1B` | 4,29:1 |

## Combinaciones prohibidas (no alcanzan 4,5:1 en texto ni 3:1 en UI)

Las pruebas deterministas de `tests/test_sala_y_diario_base.py` prohíben usar
estos colores o tokens como color de texto en `assets/sala-y-diario.css`:

| Combinación prohibida | Contraste | Motivo y alternativa |
|---|---:|---|
| `--sd-marca` (`#F3501D`) como texto sobre `#FAF9F4` / `#FBFAF6` / `#EAEAE3` | 3,42 / 3,45 / 2,99:1 | Reservado para el símbolo de marca y barras decorativas de 3 px. Para texto usar `--sd-acento` (`#AD3510`). |
| `#D34116` (activo original del prototipo) como texto pequeño sobre `#FAF9F4` | 4,39:1 | No alcanza 4,5:1. Sustituido por `--sd-acento` (`#AD3510`, 6,05:1). |
| `#99988F` (separador original del prototipo) sobre `#FAF9F4` / `#FBFAF6` | 2,75 / 2,78:1 | No alcanza ni 3:1. Sustituido por `--sd-separador` (`#6B6D65`, 5,03:1). |
| `--sd-voto-abst` (`#B4882B`) o `--sd-voto-resto` (`#A5A59C`) como texto sobre `#FBFAF6` | 3,14 / 2,36:1 | Solo para barras o indicadores gráficos acompañados de etiqueta en `--sd-tinta`. |
| `--sd-voto-no` (`#D44A28`) como texto pequeño sobre `#EAEAE3` | 3,52:1 | Solo para barras o indicadores gráficos; las etiquetas van en `--sd-tinta`. |
| `--sd-filete` (`#D7D8D0` claro / `#3A3832` oscuro) como borde de control interactivo | 1,38 / 1,41:1 | Solo para filetes decorativos. Los botones y campos usan `--sd-borde-control`. |
| `#61635C` (tinta suave clara) sobre fondos oscuros (`#1F1E1B`) | 2,72:1 | En modo oscuro `--sd-tinta-suave` cambia a `#B9B5A9` (8,13:1). |
