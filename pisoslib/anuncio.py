"""Extracción de los datos de un anuncio de Idealista.

Idealista bloquea las peticiones automáticas, así que este módulo NO descarga el
anuncio: trabaja sobre lo que tú (o Claude in Chrome con tu sesión) guardáis:

  * la página guardada desde el navegador (Archivo > Guardar como > Página web completa)
  * el texto de la página (lo que devuelve get_page_text de Claude in Chrome, o copiar y pegar)
  * una lista de URLs de fotos

Los datos se sacan del texto visible con expresiones regulares (más estable que
las clases CSS, que Idealista cambia), y del HTML cuando hay algo que solo está
en él (letras del certificado energético, fotos, plano).
"""
from __future__ import annotations

import html as htmlmod
import re
import shutil
import time
import urllib.request
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

from .util import numero_es, sin_acentos

# --------------------------------------------------------------------------- HTML -> texto
_BLOQUES = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr",
            "section", "article", "header", "footer", "span-block", "dt", "dd", "table", "nav"}


class _Texto(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg", "template"):
            self.skip += 1
        elif tag in _BLOQUES:
            self.out.append("\n")
        else:
            self.out.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg", "template"):
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOQUES:
            self.out.append("\n")
        else:
            self.out.append(" ")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_a_texto(html: str) -> str:
    p = _Texto()
    p.feed(html)
    t = "".join(p.out).replace(" ", " ")
    lineas = [re.sub(r"[ \t]+", " ", l).strip() for l in t.splitlines()]
    return "\n".join(l for l in lineas if l)


def _clase(html: str, clase: str) -> str | None:
    """Texto del primer elemento con esa clase (aproximado, sin árbol DOM)."""
    m = re.search(r'<(\w+)[^>]*class="[^"]*\b' + re.escape(clase) + r'\b[^"]*"[^>]*>(.*?)</\1>', html, re.S)
    if not m:
        return None
    return html_a_texto(m.group(2)).replace("\n", " ").strip() or None


# --------------------------------------------------------------------------- texto -> datos
MESES = {m: i + 1 for i, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())}

TIPOS = r"(piso|atico|duplex|estudio|apartamento|loft|casa|chalet|casa o chalet|planta baja)"
SIGLAS = {
    "calle": "CL", "paseo": "PS", "avenida": "AV", "plaza": "PZ", "glorieta": "GL", "ronda": "RD",
    "camino": "CM", "travesia": "TR", "carrera": "CR", "costanilla": "CO", "cuesta": "CU",
    "pasaje": "PJ", "via": "VI", "callejon": "CJ", "carretera": "CT", "bulevar": "BV",
}


def _buscar(pat, t, flags=re.I):
    m = re.search(pat, t, flags)
    return m


def separar_direccion(dir_: str) -> dict:
    """'Calle de Torres Miranda, 2' -> {sigla:'CL', calle:'TORRES MIRANDA', numero:'2', tipo_via:'Calle'}"""
    if not dir_:
        return {}
    d = dir_.strip()
    numero = None
    m = re.search(r",\s*(\d+[A-Za-z]?)\b", d) or re.search(r"\s(\d+[A-Za-z]?)\s*$", d)
    if m:
        numero = m.group(1)
        d = d[: m.start()]
    d = re.split(r",", d)[0].strip()
    plano = sin_acentos(d).lower()
    sigla = None
    tipo_via = None
    for k, v in SIGLAS.items():
        if plano.startswith(k + " "):
            sigla, tipo_via = v, k
            d = d[len(k):].strip()
            break
    d = re.sub(r"^(de\s+la|de\s+los|de\s+las|del|de)\s+", "", d, flags=re.I)
    calle = sin_acentos(d).upper().strip()
    return {"sigla": sigla or "CL", "tipo_via": tipo_via, "calle": calle, "numero": numero}


def _fecha(texto: str, hoy: date | None = None) -> tuple[str | None, str | None]:
    hoy = hoy or date.today()
    m = _buscar(r"(anuncio actualizado[^\n]*)", texto)
    if not m:
        return None, None
    raw = m.group(1).strip()
    s = sin_acentos(raw).lower()
    if "hoy" in s:
        return hoy.isoformat(), raw
    if "ayer" in s:
        return (hoy - timedelta(days=1)).isoformat(), raw
    m2 = re.search(r"hace\s+(\d+)\s+(dia|semana|mes)", s)
    if m2:
        n = int(m2.group(1)) * {"dia": 1, "semana": 7, "mes": 30}[m2.group(2)]
        return (hoy - timedelta(days=n)).isoformat(), raw
    m2 = re.search(r"(\d{1,2})\s+de\s+([a-z]+)(?:\s+de\s+(\d{4}))?", s)
    if m2 and m2.group(2) in MESES:
        y = int(m2.group(3)) if m2.group(3) else hoy.year
        f = date(y, MESES[m2.group(2)], int(m2.group(1)))
        if not m2.group(3) and f > hoy:
            f = f.replace(year=y - 1)
        return f.isoformat(), raw
    return None, raw


def extraer(texto: str, html: str | None = None, hoy: date | None = None) -> dict:
    """Saca los datos del anuncio del texto visible (y del HTML si lo hay).

    Devuelve solo las claves que ha podido determinar.
    """
    t = texto.replace(" ", " ")
    n = sin_acentos(t).lower()          # versión normalizada para buscar
    a: dict = {}

    # Título y dirección: "Piso en venta en Calle de Torres Miranda, 2"
    m = re.search(r"^\s*" + TIPOS + r"\s+en\s+venta\s+en\s+(.+)$", n, re.M)
    if m:
        ini = m.start(2)
        linea_orig = t[m.start():m.end()]
        dir_orig = t[ini:m.end()].strip()
        a["titulo"] = linea_orig.strip()
        a["tipo"] = m.group(1)
        a["direccion"] = dir_orig
        a.update({k: v for k, v in separar_direccion(dir_orig).items() if v})
        # la línea siguiente suele ser "Barrio, Madrid" o "Barrio, Distrito, Madrid"
        resto = t[m.end():].lstrip("\n").split("\n", 1)[0].strip()
        if resto and "madrid" in sin_acentos(resto).lower() and len(resto) < 90:
            partes = [p.strip() for p in resto.split(",")]
            a["barrio"] = re.sub(r"(?i)^barrio de\s+", "", partes[0])
            if len(partes) >= 3:
                a["distrito"] = re.sub(r"(?i)^distrito\s+", "", partes[1])
    if html:
        tm = _clase(html, "main-info__title-main")
        if tm and "direccion" not in a:
            m = re.search(r"en venta en (.+)$", tm, re.I)
            if m:
                a["titulo"] = tm
                a["direccion"] = m.group(1).strip()
                a.update({k: v for k, v in separar_direccion(a["direccion"]).items() if v})
        tmin = _clase(html, "main-info__title-minor")
        if tmin:
            partes = [p.strip() for p in tmin.split(",")]
            a["barrio"] = re.sub(r"(?i)^barrio de\s+", "", partes[0])
            if len(partes) >= 3:
                a["distrito"] = re.sub(r"(?i)^distrito\s+", "", partes[1])
        # lista de ubicación del mapa: calle, barrio, distrito, ciudad
        m = re.search(r'id="headerMap".*?<ul[^>]*>(.*?)</ul>', html, re.S)
        if m:
            items = [html_a_texto(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", m.group(1), re.S)]
            items = [i for i in items if i]
            for it in items:
                s = sin_acentos(it).lower()
                if s.startswith("barrio"):
                    a["barrio"] = re.sub(r"(?i)^barrio\s+(de\s+)?", "", it).strip()
                elif s.startswith("distrito"):
                    a["distrito"] = re.sub(r"(?i)^distrito\s+(de\s+)?", "", it).strip()

    # Precio
    if html:
        p = _clase(html, "info-data-price")
        if p:
            a["precio"] = numero_es(re.sub(r"[^\d.,]", "", p))
    if "precio" not in a:
        m = re.search(r"(?m)^\s*(\d{1,3}(?:\.\d{3})+)\s*(?:€|eur)", t)
        if m:
            a["precio"] = numero_es(m.group(1))

    # Superficies
    m = _buscar(r"(\d[\d.,]*)\s*m(?:²|2)\s*construidos", n)
    if m:
        a["m2_construidos"] = numero_es(m.group(1))
    m = _buscar(r"(\d[\d.,]*)\s*m(?:²|2)\s*utiles", n)
    if m:
        a["m2_utiles"] = numero_es(m.group(1))
    if "m2_construidos" not in a:
        m = _buscar(r"(?m)^\s*(\d{2,4})\s*m(?:²|2)\s*$", n)
        if m:
            a["m2_construidos"] = numero_es(m.group(1))

    m = _buscar(r"\b(\d+)\s*(?:habitacion(?:es)?|hab\.|dormitorios?)", n)
    if m:
        a["habitaciones"] = int(m.group(1))
    m = _buscar(r"\b(\d+)\s*banos?\b", n)
    if m:
        a["banos"] = int(m.group(1))

    # Planta y exterior/interior
    m = _buscar(r"\b(planta\s+(-?\d+)\s*[ºªao]?|bajo|entreplanta|semi-?sotano|sotano)\s*(exterior|interior)?", n)
    if m:
        a["planta_texto"] = t[m.start():m.end()].strip()
        if m.group(2) is not None:
            a["planta"] = int(m.group(2))
        else:
            a["planta"] = {"bajo": 0, "entreplanta": 0.5}.get(m.group(1).split()[0], -1)
        if m.group(3):
            a["exterior"] = m.group(3) == "exterior"
    if "exterior" not in a:
        if re.search(r"\bexterior\b", n):
            a["exterior"] = True
        elif re.search(r"\binterior\b", n):
            a["exterior"] = False

    if re.search(r"\bcon ascensor\b", n):
        a["ascensor"] = True
    elif re.search(r"\bsin ascensor\b", n):
        a["ascensor"] = False

    m = _buscar(r"construido en (\d{4})", n)
    if m:
        a["anio"] = int(m.group(1))

    m = _buscar(r"(segunda mano/buen estado|segunda mano/para reformar|promocion de obra nueva|obra nueva)", n)
    if m:
        a["estado"] = {"segunda mano/buen estado": "buen estado",
                       "segunda mano/para reformar": "para reformar"}.get(m.group(1), "obra nueva")

    m = _buscar(r"calefaccion (central|individual)(?:\s*:\s*([^\n]+))?", n)
    if m:
        a["calefaccion"] = m.group(1) + (f" ({m.group(2).strip()})" if m.group(2) else "")
    elif re.search(r"sin calefaccion", n):
        a["calefaccion"] = "no"

    a["aire"] = bool(re.search(r"aire acondicionado", n)) or None
    if re.search(r"por conductos", n) and a.get("aire"):
        a["aire"] = "por conductos"
    a["trastero"] = bool(re.search(r"\btrastero\b", n)) or None
    m = _buscar(r"plaza de garaje[^\n]*", n)
    if m:
        a["garaje"] = t[m.start():m.end()].strip()
    a["terraza"] = bool(re.search(r"\bterraza\b", n)) or None
    a["conserje"] = bool(re.search(r"\b(conserje|portero fisico|porteria)\b", n)) or None
    m = _buscar(r"orientacion\s+([a-z ,y-]+)", n)
    if m:
        a["orientacion"] = m.group(1).strip(" ,")

    # Certificado energético
    m = _buscar(r"consumo:?\s*(?:([a-g])\s+)?([\d.,]+)\s*kwh", n)
    if m:
        a["cert_consumo"] = numero_es(m.group(2))
        if m.group(1):
            a["cert_consumo_letra"] = m.group(1).upper()
    m = _buscar(r"emisiones:?\s*(?:([a-g])\s+)?([\d.,]+)\s*kg", n)
    if m:
        a["cert_emisiones"] = numero_es(m.group(2))
        if m.group(1):
            a["cert_emisiones_letra"] = m.group(1).upper()
    if html:
        letras = re.findall(r"icon-energy-c-([a-g])\b", html, re.I)
        if letras:
            a.setdefault("cert_consumo_letra", letras[0].upper())
            if len(letras) > 1:
                a.setdefault("cert_emisiones_letra", letras[1].upper())
    if re.search(r"certificado energetico[^\n]*\n?[^\n]*(en tramite)", n):
        a.setdefault("cert_consumo_letra", "en trámite")
    elif re.search(r"\bexento\b", n):
        a.setdefault("cert_consumo_letra", "exento")

    # Descripción (bloque tras "Comentario del anunciante")
    desc = _clase(html, "comment") if html else None
    if not desc:
        m = re.search(r"(?is)comentario del anunciante\s*\n(.+?)(?:\n\s*(?:ver descripcion|traducir|caracteristicas basicas)\b)", n)
        if m:
            desc = t[m.start(1):m.end(1)].strip()
    if desc:
        a["descripcion"] = desc
        if a.get("estado") == "buen estado" and re.search(r"reformad", sin_acentos(desc).lower()):
            a["estado"] = "buen estado (reformado)"

    # Anunciante
    if html:
        nombre = _clase(html, "professional-name") or _clase(html, "advertiser-name")
        if nombre:
            a["anunciante"] = re.sub(r"\s+", " ", nombre)
            a["tipo_anunciante"] = "particular" if "particular" in nombre.lower() else "profesional"
    if "anunciante" not in a and re.search(r"(?m)^\s*particular\s*$", n):
        a["anunciante"] = "Particular"
        a["tipo_anunciante"] = "particular"

    # Referencia
    m = _buscar(r"referencia(?: del anuncio)?:?\s*\n?\s*([A-Za-z0-9/_.-]{3,})", t)
    if m:
        a["referencia"] = m.group(1)
    if html and "referencia" not in a:
        r = _clase(html, "txt-ref")
        if r:
            a["referencia"] = r

    a["fecha"], a["fecha_texto"] = _fecha(t, hoy)

    # Bajadas de precio
    if html:
        pa = _clase(html, "pricedown_price")
        if pa:
            a["precio_anterior"] = numero_es(re.sub(r"[^\d.,]", "", pa))
    m = _buscar(r"(ha bajado[^\n]*|bajada de precio[^\n]*)", t)
    if m:
        a["bajada_texto"] = m.group(1).strip()

    return {k: v for k, v in a.items() if v is not None}


# --------------------------------------------------------------------------- fotos
IMG_RE = re.compile(r"""https?://img\d*\.idealista\.com/[^"'\s)<>]+?\.(?:jpe?g|webp|png)""", re.I)


def urls_fotos(html: str) -> list[dict]:
    """URLs de fotos del anuncio en el HTML, sin repetir, marcando las que parecen plano."""
    vistos: dict[str, dict] = {}
    for m in IMG_RE.finditer(html):
        u = htmlmod.unescape(m.group(0))
        clave = u.rsplit("/", 1)[-1].split("?")[0]
        despues = html[m.end(): m.end() + 160]
        corte = re.search(r"https?://|[}<]", despues)
        despues = despues[: corte.start()] if corte else despues
        contexto = sin_acentos(html[max(0, m.start() - 80): m.start()] + despues).lower()
        contexto = contexto.rsplit("}", 1)[-1].rsplit(">", 1)[-1]
        es_plano = bool(re.search(r"\bplanos?\b|\"plan\"|tag[\"':= ]+plan|isplan[\"':= ]+true", contexto))
        previo = vistos.get(clave)
        # nos quedamos con la variante de mayor tamaño (URL más larga suele ser XL)
        if not previo or ("XL" in u and "XL" not in previo["url"]):
            vistos[clave] = {"url": u, "plano": es_plano or bool(previo and previo["plano"])}
        elif es_plano:
            previo["plano"] = True
    return list(vistos.values())


def fotos_locales(html_path: Path) -> list[Path]:
    """Imágenes de la carpeta <nombre>_files que crea 'Guardar como página web completa'."""
    base = html_path.with_suffix("")
    cands = [Path(str(base) + "_files"), Path(str(base) + "_archivos"), Path(str(base) + "-Dateien")]
    out = []
    for c in cands:
        if c.is_dir():
            for f in sorted(c.iterdir()):
                if f.suffix.lower() in (".jpg", ".jpeg", ".webp", ".png") and f.stat().st_size > 15_000:
                    out.append(f)
    return out


def descargar(urls: list[str], destino: Path, referer: str | None = None, pausa: float = 0.8) -> list[Path]:
    """Descarga las fotos de UN anuncio, despacio y con cabeceras de navegador.

    Si Idealista responde con la verificación de seguridad, no insiste: guarda la
    página completa desde el navegador y usa --html.
    """
    destino.mkdir(parents=True, exist_ok=True)
    out = []
    for i, u in enumerate(urls, 1):
        ext = Path(u.split("?")[0]).suffix.lower() or ".jpg"
        f = destino / f"{i:02d}{ext}"
        if f.exists() and f.stat().st_size > 0:
            out.append(f)
            continue
        req = urllib.request.Request(u, headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                          "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
            **({"Referer": referer} if referer else {}),
        })
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                tipo = r.headers.get("Content-Type", "")
                datos = r.read()
            if not tipo.startswith("image/"):
                print(f"  ! {u}: no es una imagen ({tipo}); paro las descargas.")
                break
            f.write_bytes(datos)
            out.append(f)
        except Exception as e:  # noqa: BLE001
            print(f"  ! No se pudo descargar {u}: {e}")
            if "403" in str(e):
                print("    Descarga rechazada (403). Guarda la página completa desde el navegador y usa ese .html.")
                break
        time.sleep(pausa)
    return out


def copiar(fuentes: list[Path], destino: Path) -> list[Path]:
    destino.mkdir(parents=True, exist_ok=True)
    out = []
    for i, f in enumerate(fuentes, 1):
        d = destino / f"{i:02d}{f.suffix.lower()}"
        shutil.copy2(f, d)
        out.append(d)
    return out
