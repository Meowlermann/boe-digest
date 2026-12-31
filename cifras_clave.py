"""Cifras clave destacadas: componente reutilizable (sin tarjetas ni subrayados).

Uso:

    from cifras_clave import cifras_clave
    html = cifras_clave([
        {"valor": "3,5 %", "etiqueta": "subida general",
         "nota": "art. 2.1", "url": "https://www.boe.es/diario_boe/txt.php?id=…"},
        ...
    ])

Cada item es un dict con:
- ``valor`` (obligatorio): solo la cifra o la fecha, en una línea, p. ej. «3,5 %», «3.481 €» o «1 ene. 2027».
- ``etiqueta`` (opcional): texto breve bajo la cifra, p. ej. «subida general».
- ``nota`` (opcional): referencia pequeña, p. ej. el artículo.
- ``url`` (opcional): si existe, la nota enlaza a esa URL (enlace por color y peso).

Se pinta como una lista <ul class="cifras-clave"> separada por filetes, sin
cajas. Con 2 o 3 items caben en una fila a 360 px. Todos los valores tienen el
mismo tamaño y no se parten; las etiquetas quedan alineadas. Los estilos están en
assets/style.css («Cifras clave»). Pensado para la portada, /diputados/ y las
páginas temáticas.
"""

from __future__ import annotations

import html as html_mod


def _esc(s) -> str:
    return html_mod.escape(str(s or ""), quote=False)


def _attr(s) -> str:
    return html_mod.escape(str(s or ""), quote=True)


def cifras_clave(items: list[dict], etiqueta_lista: str = "Cifras clave") -> str:
    """HTML de la fila de cifras clave, o '' si no hay items con valor."""
    validos = [x for x in (items or []) if isinstance(x, dict) and str(x.get("valor") or "").strip()]
    if not validos:
        return ""
    lis = []
    for x in validos:
        valor = _esc(x["valor"]).replace(" ", "&nbsp;")
        partes = [f'<b class="cifra-valor">{valor}</b>']
        if x.get("etiqueta"):
            partes.append(f'<span class="cifra-etiqueta">{_esc(x["etiqueta"])}</span>')
        if x.get("nota"):
            if x.get("url"):
                partes.append(
                    f'<span class="cifra-nota"><a href="{_attr(x["url"])}" target="_blank" '
                    f'rel="noopener">{_esc(x["nota"])}</a></span>'
                )
            else:
                partes.append(f'<span class="cifra-nota">{_esc(x["nota"])}</span>')
        lis.append('<li class="cifra">' + "".join(partes) + "</li>")
    return (f'<ul class="cifras-clave" data-n="{len(validos)}" aria-label="{_attr(etiqueta_lista)}">'
            + "".join(lis) + "</ul>")
