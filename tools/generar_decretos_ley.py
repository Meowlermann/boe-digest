"""Genera curated/decretos_ley.json, la copia fija del panel «Decretos-ley»
(decretos_ley.py).

Se ejecuta a mano y el JSON se commitea: el build no lo regenera ni usa la red.

    python tools/generar_decretos_ley.py [--data-dir data]

1. Los decretos-leyes publicados en el BOE salen de las ediciones del sitio
   (data/*.json: título oficial, identificador, número y fecha del BOE).
2. Si el buscador de iniciativas del Congreso responde (sin esquivar bloqueos
   403), se leen las fichas de expediente de la serie 130; si responde 403 o no
   está accesible, se conservan las fichas ya guardadas en curated/decretos_ley.json.
3. Para cada RDL, las resoluciones del Congreso que ordenan publicar el acuerdo
   de convalidación o derogación salen del BOE respetando robots_boe.py
   (/diario_boe/txt.php?id=, nunca xml.php): primero de las
   referencias posteriores del RDL (en data/*.json o en su página HTML del BOE)
   y, si no consta, de los sumarios de la API de datos abiertos del BOE.
4. Entran los RDL desde el primero de votos_rdl. Lo que no trae ninguna fuente
   queda vacío: no se deduce.
5. Misma entrada, mismo fichero: claves ordenadas y sin fecha de generación.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import html
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

from bs4 import BeautifulSoup

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import decretos_ley as dl  # noqa: E402
import referencias_boe  # noqa: E402
import robots_boe  # noqa: E402
import votos_rdl as vr  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (compatible; TerceraCamara/1.0; +https://terceracamara.es)"}
FIN_HUECOS = 8
MESES = {
    "enero": "01", "febrero": "02", "marzo": "03", "abril": "04",
    "mayo": "05", "junio": "06", "julio": "07", "agosto": "08",
    "septiembre": "09", "octubre": "10", "noviembre": "11", "diciembre": "12",
}


def _get(url: str, intentos: int = 3) -> str:
    if "www.boe.es" in url and not robots_boe.permitido(url):
        raise ValueError(f"URL excluida por robots_boe.py: {url}")
    req = urllib.request.Request(url, headers=UA)
    for i in range(intentos):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError:
            raise
        except OSError:
            if i == intentos - 1:
                raise
            time.sleep(5)
    return ""


def ficha(expte: str) -> dict | None:
    """Lo que trae la ficha oficial del expediente, o None si no hay ficha."""
    t = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", _get(dl.EXPTE_URL.format(expte=expte)))).split())
    m = re.search(r"Real Decreto-Ley\. (Real Decreto-ley \d+/\d{4}, .+?) \(" + re.escape(expte) + r"\)", t)
    if not m:
        return None
    titulo = m.group(1).strip()
    num = dl.RE_NUM.match(titulo)
    out = {"expediente": expte, "numero": num.group(0), "titulo": titulo,
           "estado_campo": "", "estado": "", "organo": "", "boe": ""}
    r = re.search(r"Resultado tramitación (.+?) Tramitación seguida por la iniciativa", t)
    s = re.search(r"Situación actual (.+?) Tramitación seguida por la iniciativa", t)
    if r and len(r.group(1)) <= 120:
        out["estado_campo"], out["estado"] = "Resultado tramitación", r.group(1).strip()
    elif s and len(s.group(1)) <= 120:
        out["estado_campo"], out["estado"] = "Situación actual", s.group(1).strip()
    o = re.search(r"Tramitación seguida por la iniciativa (Pleno|Diputación Permanente) ", t)
    if o:
        out["organo"] = o.group(1)
    b = re.search(r"BOE Núm: (\d+) de (\d{2}/\d{2}/\d{4})", t)
    if b:
        out["boe"] = f"BOE núm. {b.group(1)}, de {b.group(2)}"
    return out


def _boe_html(ident: str) -> str:
    return _get(dl.BOE_URL.format(id=ident))


def _campo(xml: str, etiqueta: str) -> str:
    m = re.search(rf"<{etiqueta}[^>]*>(.*?)</{etiqueta}>", xml, re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()) if m else ""


def _boe_de_html(pagina: str) -> str:
    m = re.search(
        r"«BOE»\s+núm\.\s*(\d+),\s+de\s+(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(\d{4})",
        pagina,
        re.I,
    )
    if not m:
        return ""
    mes = MESES.get(m.group(3).lower())
    if not mes:
        return ""
    return f"BOE núm. {m.group(1)}, de {int(m.group(2)):02d}/{mes}/{m.group(4)}"


_SUMARIOS: dict = {}


def sumario(aaaammdd: str) -> list[tuple[str, str]]:
    """[(identificador, título)] del sumario oficial del BOE de ese día (vacío
    si no hay BOE ese día o falla la descarga). Con caché por día."""
    if aaaammdd not in _SUMARIOS:
        url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{aaaammdd}"
        if not robots_boe.permitido(url):
            _SUMARIOS[aaaammdd] = []
            return _SUMARIOS[aaaammdd]
        req = urllib.request.Request(url, headers={**UA, "Accept": "application/xml"})
        t = ""
        for _ in range(3):
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    t = r.read().decode("utf-8", "replace")
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(5)
        _SUMARIOS[aaaammdd] = [(_campo(it, "identificador"), _campo(it, "titulo"))
                               for it in re.findall(r"<item>(.*?)</item>", t, re.S)]
    return _SUMARIOS[aaaammdd]


def resolucion_en_sumarios(numero: str, boe: str, dias_max: int = 60) -> str:
    """Si el RDL no enlaza su resolución en el BOE (pasa con las derogaciones),
    se busca en los sumarios desde el día de su BOE hasta hoy (como mucho
    dias_max días) una resolución del Congreso sobre ese RDL."""
    m = re.search(r"de (\d{2})/(\d{2})/(\d{4})$", boe or "")
    if not m:
        return ""
    d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    hoy = dt.date.today()
    for _ in range(dias_max):
        if d > hoy:
            break
        for ident, tit in sumario(d.strftime("%Y%m%d")):
            t = dl.RE_RESOLUCION.match(tit)
            if t and t.group(2) == numero:
                return ident
        d += dt.timedelta(days=1)
    return ""


def id_en_sumario(numero: str, boe: str) -> str:
    """Identificador del RDL en el sumario oficial del día de su BOE
    («BOE núm. N, de dd/mm/aaaa»)."""
    m = re.search(r"de (\d{2})/(\d{2})/(\d{4})$", boe or "")
    if not m:
        return ""
    for ident, tit in sumario(f"{m.group(3)}{m.group(2)}{m.group(1)}"):
        if tit.startswith(numero + ","):
            return ident
    return ""


def leer_resolucion_boe(ref: str, origen: str) -> dict:
    """Lee la resolución del BOE desde /diario_boe/txt.php?id= (permitido por
    robots_boe.py) y extrae el acuerdo literal."""
    pagina = _boe_html(ref)
    soup = BeautifulSoup(pagina, "html.parser")
    tit_el = soup.find("h3", class_="documento-tit")
    cuerpo_el = soup.find("div", id="textoxslt")
    titulo = " ".join(tit_el.get_text(" ", strip=True).split()) if tit_el else ""
    cuerpo = " ".join(cuerpo_el.get_text(" ", strip=True).split()) if cuerpo_el else ""
    res = dl.resolucion_de_texto(titulo, cuerpo)
    if not res:
        print(f"AVISO: {ref} no encaja con el patrón de resolución; no se usa")
        return {}
    return {
        "id": ref,
        "boe": _boe_de_html(pagina),
        "acuerdo": res["acuerdo"],
        "objeto": res["objeto"],
        "fuente": origen,
    }


def resolucion(id_rdl: str, numero: str = "", boe: str = "", refs_locales: dict | None = None, buscar_sumarios: bool = True) -> dict:
    """La resolución del Congreso que publica el acuerdo de convalidación o
    derogación: primero desde las referencias posteriores del RDL (locales o en
    su página HTML del BOE) y, si no consta, en los sumarios del BOE."""
    refs: list[tuple[str, str]] = []
    if refs_locales:
        rr = dl.resolucion_de_referencias(numero, refs_locales)
        if rr:
            refs.append((rr["id"], "BOE (referencias posteriores del real decreto-ley)"))
    if not refs and id_rdl:
        pagina = _boe_html(id_rdl)
        soup = BeautifulSoup(pagina, "html.parser")
        ext = referencias_boe.extraer_html(soup, id_rdl)
        rr = dl.resolucion_de_referencias(numero, ext)
        if rr:
            refs.append((rr["id"], "BOE (referencias posteriores del real decreto-ley)"))
    if not refs and buscar_sumarios and numero:
        ref = resolucion_en_sumarios(numero, boe)
        if ref:
            refs.append((ref, "BOE (sumario del día)"))
    for ref, origen in refs:
        leida = leer_resolucion_boe(ref, origen)
        if leida:
            return leida
    return {}


def del_boe(data_dir: pathlib.Path) -> dict:
    """{«Real Decreto-ley N/YYYY»: {id_boe, titulo, boe, referencias}} de las
    ediciones del sitio."""
    out = {}
    for f in sorted(glob.glob(str(data_dir / "20*.json"))):
        try:
            d = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        b = d.get("boe") or {}
        for s in b.get("stories") or []:
            t = " ".join((s.get("titulo_oficial") or "").split())
            m = dl.RE_NUM.match(t)
            if m and m.group(0) not in out and b.get("fechaISO") and b.get("numero"):
                a, mm, dd = b["fechaISO"].split("-")
                out[m.group(0)] = {
                    "id_boe": s.get("ref") or "",
                    "titulo": t,
                    "boe": f"BOE núm. {b['numero']}, de {dd}/{mm}/{a}",
                    "referencias": s.get("referencias") or {},
                }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=pathlib.Path, default=RAIZ / "data")
    args = ap.parse_args()

    votos = vr.cargar()
    if not votos:
        print("ERROR: falta curated/votos_rdl.json")
        return 1
    primero = min(votos["votaciones"], key=lambda v: dl.clave(v["texto"]))
    inicio_num = dl.clave(primero["texto"])
    expte0 = primero.get("expediente") or ""
    if not re.match(r"^130/\d{6}$", expte0):
        print("ERROR: el primer RDL de votos_rdl no tiene expediente")
        return 1

    previos = {r["numero"]: r for r in ((dl.cargar() or {}).get("decretos") or []) if r.get("numero")}
    boe = del_boe(args.data_dir)
    fichas: dict[str, dict] = {}
    n, huecos = int(expte0.split("/")[1]), 0
    while huecos < FIN_HUECOS:
        expte = f"130/{n:06d}"
        try:
            f = ficha(expte)
        except urllib.error.HTTPError as exc:
            print(f"AVISO: congreso.es devolvió HTTP {exc.code}; se conservan las fichas previas de curated/")
            fichas = {k: v for k, v in previos.items() if v.get("expediente")}
            break
        if f:
            huecos = 0
            fichas[f["numero"]] = f
        else:
            huecos += 1
        n += 1

    nums = sorted({k for k in list(previos) + list(fichas) + list(boe)
                   if dl.clave(k) >= inicio_num}, key=dl.clave)
    decretos = []
    for k in nums:
        p, f, b = previos.get(k) or {}, fichas.get(k) or {}, boe.get(k) or {}
        boe_txt = f.get("boe") or p.get("boe") or b.get("boe") or ""
        id_boe = b.get("id_boe") or p.get("id_boe") or id_en_sumario(k, boe_txt)
        res_prev = p.get("resolucion") or {}
        if res_prev.get("id") and res_prev.get("acuerdo"):
            res = res_prev
        elif id_boe:
            res = resolucion(id_boe, k, boe_txt, b.get("referencias"), buscar_sumarios=not f.get("estado"))
        else:
            res = {}
        decretos.append({
            "numero": k,
            "titulo": f.get("titulo") or p.get("titulo") or b.get("titulo") or "",
            "boe": boe_txt,
            "boe_fuente": ("ficha del Congreso" if f.get("boe")
                           else (p.get("boe_fuente") or ("edición del BOE" if b.get("boe") else ""))),
            "id_boe": id_boe,
            "expediente": f.get("expediente") or "",
            "estado_campo": f.get("estado_campo") or "",
            "estado": f.get("estado") or "",
            "organo": f.get("organo") or "",
            "resolucion": res,
        })
    datos = {"criterio": dl.ENTRADILLA, "fuente": "Fichas de expediente del Congreso (serie 130, XV Legislatura) "
             "y ediciones del BOE del sitio.", "decretos": decretos}
    dl.DATOS.write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{dl.DATOS.relative_to(RAIZ)}: {len(decretos)} decretos-leyes")
    for d in decretos:
        texto, fuente = dl.etiqueta(d)
        print(f"  {d['numero']:<26} {d['boe']:<28} {d['expediente'] or '-':<11} {texto} "
              f"[{fuente or 'sin fuente'}{': ' + d['resolucion']['id'] if fuente == 'resolucion' else ''}]"
              f"{'' if d['id_boe'] else ' · sin id BOE'}")
    fuera = dl.sin_correspondencia(datos)
    if fuera:
        print("AVISO: textos oficiales sin correspondencia (se muestran literales):")
        for x in fuera:
            print("  " + x)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
