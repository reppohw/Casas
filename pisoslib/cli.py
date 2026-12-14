"""Línea de comandos: ./pisos <orden> ...   (o python3 -m pisoslib <orden> ...)

  analiza <página.html | texto.txt | carpeta>   todo de una vez: crea el piso, extrae, fotos, Catastro y Excel
  nuevo "<nombre>" [--url URL]                  crea la carpeta de un piso a mano
  anuncio <piso> [--html F] [--texto F] [--fotos-urls F] [--plano N|archivo]
  catastro <piso> [--numero N | --numeros 31-45] [--planta P] [--puerta X] [--calle "..."] [--sigla PS]
  pon <piso> manual.ruido=4 anuncio.banos=2 ...  cambia datos (manual.* y anuncio.*)
  plano [<piso>]                                 abre el editor de planos en el navegador
  excel                                          regenera comparativo.xlsx
  lista                                          pisos y qué les falta
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

from . import VERSION, anuncio, catastro, excel, modelo
from .util import DATOS, hoy, numero_es, slug


# --------------------------------------------------------------------------- ayudantes
def _valor(s: str):
    t = s.strip()
    if t.lower() in ("", "null", "none", "-"):
        return None
    if t.lower() in ("si", "sí", "true", "yes"):
        return True
    if t.lower() in ("no", "false"):
        return False
    if re.fullmatch(r"-?[\d.,]+", t):
        return numero_es(t)
    return t


def _nombre_y_id(a: dict, fallback: str) -> tuple[str, str]:
    calle = a.get("calle")
    if not calle:
        n = fallback
        return n, slug(n)
    nombre = calle.title()
    for x in (" De ", " Del ", " La ", " El ", " Los ", " Las ", " Y "):
        nombre = nombre.replace(x, x.lower())
    if a.get("numero"):
        nombre += f" {a['numero']}"
    if a.get("planta") is not None:
        p = a["planta"]
        nombre += ", bajo" if p == 0 else f", {p}º"
    if a.get("barrio"):
        nombre += f" ({a['barrio']})"
    return nombre, slug(nombre.split(" (")[0])


def _registrar_precio(piso: dict):
    p = piso["anuncio"].get("precio")
    if not p:
        return
    h = piso.setdefault("historial_precio", [])
    if not h or h[-1]["precio"] != p:
        h.append({"fecha": hoy(), "precio": p})


def _aplicar_anuncio(piso: dict, datos: dict, fuente: str):
    cambios = []
    for k, v in datos.items():
        if v is None:
            continue
        if piso["anuncio"].get(k) != v:
            piso["anuncio"][k] = v
            cambios.append(k)
    piso["fuentes"]["anuncio"] = fuente
    _registrar_precio(piso)
    return cambios


def _fotos_desde(piso: dict, html_path: Path | None, html: str | None, urls_file: Path | None, descargar: bool):
    d = modelo.carpeta(piso["id"])
    fotos_dir = d / "fotos"
    hechas: list[Path] = []
    plano_idx = []
    if html_path:
        locales = anuncio.fotos_locales(html_path)
        if locales:
            hechas = anuncio.copiar(locales, fotos_dir)
            print(f"  {len(hechas)} fotos copiadas de la carpeta de la página guardada")
    urls = []
    if html:
        info = anuncio.urls_fotos(html)
        urls = [i["url"] for i in info]
        plano_idx = [n for n, i in enumerate(info, 1) if i["plano"]]
    if urls_file:
        extra = [l.strip() for l in Path(urls_file).read_text().splitlines() if l.strip().startswith("http")]
        urls += [u for u in extra if u not in urls]
    if urls:
        (d / "anuncio" / "fotos_urls.txt").write_text("\n".join(urls) + "\n")
    if not hechas and urls and descargar:
        print(f"  Descargando {len(urls)} fotos (una a una)…")
        hechas = anuncio.descargar(urls, fotos_dir, referer=piso.get("url"))
    if hechas:
        piso["fotos"] = [str(f.relative_to(d)) for f in hechas]
    if plano_idx and not piso.get("plano_original") and hechas and len(hechas) >= plano_idx[0]:
        _fijar_plano(piso, hechas[plano_idx[0] - 1])
        print(f"  El plano parece ser la foto {plano_idx[0]} (revísalo)")


def _fijar_plano(piso: dict, origen: Path):
    d = modelo.carpeta(piso["id"])
    destino = d / "plano" / ("plano" + origen.suffix.lower())
    destino.parent.mkdir(parents=True, exist_ok=True)
    if origen.resolve() != destino.resolve():
        shutil.copy2(origen, destino)
    piso["plano_original"] = str(destino.relative_to(d))
    if destino.suffix == ".pdf":
        # el editor no pinta PDF: sacamos la primera página como imagen de fondo
        try:
            import pymupdf as fitz  # noqa: PLC0415
        except ImportError:
            try:
                import fitz  # noqa: PLC0415
            except ImportError:
                print("  Plano en PDF guardado. Para verlo de fondo en el editor instala PyMuPDF: pip install pymupdf")
                return
        doc = fitz.open(destino)
        png = destino.with_suffix(".png")
        doc[0].get_pixmap(dpi=200).save(png)
        piso["plano_pdf"] = piso["plano_original"]
        piso["plano_original"] = str(png.relative_to(d))
        print(f"  PDF convertido a imagen para el editor: {piso['plano_original']} (la v2 sacará los muros del PDF)")


def _leer_entrada(ruta: Path) -> tuple[str, str | None, Path | None, list[Path]]:
    """Devuelve (texto, html, ruta_html, capturas) a partir de un archivo o una carpeta."""
    capturas: list[Path] = []
    html_path = None
    texto = ""
    html = None
    archivos = [ruta] if ruta.is_file() else sorted(p for p in ruta.iterdir() if p.is_file())
    for f in archivos:
        s = f.suffix.lower()
        if s in (".html", ".htm") and html is None:
            html_path = f
            html = f.read_text(encoding="utf-8", errors="replace")
            texto = anuncio.html_a_texto(html) + "\n" + texto
        elif f.name == "fotos_urls.txt":
            continue
        elif s in (".txt", ".md"):
            texto += "\n" + f.read_text(encoding="utf-8", errors="replace")
        elif s in (".png", ".jpg", ".jpeg", ".webp", ".heic"):
            capturas.append(f)
    return texto, html, html_path, capturas


# --------------------------------------------------------------------------- órdenes
def cmd_nuevo(a):
    p = modelo.nuevo(a.nombre, a.url, a.id)
    print(f"Piso creado: {p['id']}  ->  {modelo.carpeta(p['id'])}")


def cmd_anuncio(a):
    pid = modelo.resolver(a.piso)
    piso = modelo.cargar(pid)
    d = modelo.carpeta(pid)
    texto, html, html_path = "", None, None
    if a.html:
        html_path = Path(a.html)
        html = html_path.read_text(encoding="utf-8", errors="replace")
        shutil.copy2(html_path, d / "anuncio" / "pagina.html")
        texto = anuncio.html_a_texto(html)
    if a.texto:
        t = Path(a.texto).read_text(encoding="utf-8", errors="replace")
        if Path(a.texto).resolve() != (d / "anuncio" / "texto.txt").resolve():
            (d / "anuncio" / "texto.txt").write_text(t, encoding="utf-8")
        texto += "\n" + t
    if texto.strip():
        datos = anuncio.extraer(texto, html)
        cambios = _aplicar_anuncio(piso, datos, "html" if html else "texto")
        print(f"  Datos del anuncio: {len(datos)} campos ({', '.join(cambios) or 'sin cambios'})")
    if a.url:
        piso["url"] = a.url
    _fotos_desde(piso, html_path, html, Path(a.fotos_urls) if a.fotos_urls else None, not a.sin_fotos)
    if a.plano:
        if re.fullmatch(r"\d+", a.plano):
            n = int(a.plano)
            if n > len(piso["fotos"]):
                raise SystemExit(f"Solo hay {len(piso['fotos'])} fotos")
            _fijar_plano(piso, d / piso["fotos"][n - 1])
        else:
            _fijar_plano(piso, Path(a.plano))
        print(f"  Plano original: {piso['plano_original']}")
    modelo.guardar(piso)
    _faltan(piso)


def cmd_analiza(a):
    ruta = Path(a.entrada).expanduser()
    if not ruta.exists():
        raise SystemExit(f"No existe {ruta}")
    texto, html, html_path, capturas = _leer_entrada(ruta)
    datos = anuncio.extraer(texto, html) if texto.strip() else {}
    nombre, pid = _nombre_y_id(datos, a.nombre or ruta.stem)
    if a.nombre:
        nombre = a.nombre
    if a.id:
        pid = a.id
    nuevo = not (modelo.carpeta(pid) / "piso.json").exists()
    piso = modelo.nuevo(nombre, a.url, pid)
    d = modelo.carpeta(pid)
    print(f"{'Nuevo piso' if nuevo else 'Actualizando'}: {pid}")
    if html_path:
        shutil.copy2(html_path, d / "anuncio" / "pagina.html")
    if texto.strip():
        (d / "anuncio" / "texto.txt").write_text(texto, encoding="utf-8")
    for c in capturas:
        shutil.copy2(c, d / "anuncio" / c.name)
    if capturas:
        print(f"  {len(capturas)} capturas guardadas en anuncio/ (Claude las lee y completa con ./pisos pon)")
    if a.url:
        piso["url"] = a.url
    cambios = _aplicar_anuncio(piso, datos, "html" if html else "texto") if datos else []
    print(f"  Datos del anuncio: {len(datos)} campos" + (f" ({', '.join(cambios)})" if cambios else ""))
    urls_f = ruta / "fotos_urls.txt" if ruta.is_dir() else None
    _fotos_desde(piso, html_path, html, urls_f if urls_f and urls_f.exists() else None, not a.sin_fotos)
    modelo.guardar(piso)
    if not a.sin_catastro:
        _catastro(piso, a)
    _faltan(piso)
    if not a.sin_excel:
        excel.generar()


def _catastro(piso, a):
    try:
        cat = catastro.resolver_piso(
            piso, modelo.carpeta(piso["id"]) / "catastro",
            numero=getattr(a, "numero", None), numeros=getattr(a, "numeros", None),
            planta=getattr(a, "planta", None), puerta=getattr(a, "puerta", None),
            calle=getattr(a, "calle", None), sigla=getattr(a, "sigla", None))
    except catastro.ErrorCatastro as e:
        print(f"  Catastro: {e}")
        return
    except OSError as e:
        print(f"  Catastro: sin conexión ({e})")
        return
    piso["catastro"] = cat
    inm = cat["inmueble"]
    print(f"  Catastro: {inm.get('rc')} · {inm.get('superficie')} m² "
          f"({inm.get('superficie_vivienda')} + {inm.get('superficie_comunes')} comunes) · {inm.get('anio')}"
          + ("" if cat.get("seguro") else "  [DUDOSO]"))
    if cat.get("nota"):
        print("  " + cat["nota"])
    if not cat.get("seguro") and cat.get("candidatos"):
        for c in cat["candidatos"][:5]:
            print(f"    - {c.get('numero_portal')} {c.get('planta')}º{c.get('puerta')}: {c.get('superficie')} m² (dif. {c.get('diferencia_m2')})")
    modelo.guardar(piso)


def cmd_catastro(a):
    pid = modelo.resolver(a.piso)
    piso = modelo.cargar(pid)
    _catastro(piso, a)
    if not a.sin_excel:
        excel.generar()


def cmd_pon(a):
    pid = modelo.resolver(a.piso)
    piso = modelo.cargar(pid)
    for par in a.pares:
        if "=" not in par:
            raise SystemExit(f"'{par}' no es clave=valor")
        k, v = par.split("=", 1)
        sec, _, campo = k.partition(".")
        if not campo:
            sec, campo = "manual", sec
        if sec not in ("manual", "anuncio") and k not in ("url", "nombre"):
            raise SystemExit("Usa manual.<campo> o anuncio.<campo> (o url=, nombre=)")
        val = _valor(v) if campo not in ("descripcion", "notas", "direccion", "referencia", "portal", "numero") else (v or None)
        if k in ("url", "nombre"):
            piso[k] = val
        else:
            if campo not in piso[sec]:
                print(f"  (aviso) campo nuevo en {sec}: {campo}")
            piso[sec][campo] = val
        print(f"  {k} = {val!r}")
    _registrar_precio(piso)
    modelo.guardar(piso)
    if not a.sin_excel:
        excel.generar()


def cmd_plano(a):
    from . import servidor
    pid = modelo.resolver(a.piso) if a.piso else None
    servidor.servir(pid, a.puerto, not a.no_abrir)


def cmd_excel(a):
    excel.generar(importar=not a.sin_importar)


def _faltan(piso) -> list[str]:
    an, m = piso["anuncio"], piso["manual"]
    f = []
    for k, n in (("precio", "precio"), ("m2_construidos", "m²"), ("habitaciones", "habitaciones"), ("banos", "baños"),
                 ("planta", "planta"), ("anio", "año"), ("estado", "estado"), ("calefaccion", "calefacción")):
        if an.get(k) in (None, ""):
            f.append(n)
    if not (piso.get("catastro") or {}).get("inmueble"):
        f.append("Catastro" + ("" if (an.get("numero") or m.get("portal")) else " (falta el nº del portal)"))
    if not piso.get("fotos"):
        f.append("fotos")
    if not piso.get("plano_original"):
        f.append("plano original")
    pl = modelo.plano(piso["id"])
    if not modelo.resumen_plano(pl):
        f.append("plano calcado (m² útiles)")
    if m.get("comunidad_mes") is None:
        f.append("comunidad")
    if m.get("ruido") is None:
        f.append("ruido")
    if f:
        print("  Falta: " + ", ".join(f))
    return f


def cmd_lista(_a):
    ps = modelo.todos()
    if not ps:
        print("No hay pisos. Empieza con: ./pisos analiza <página guardada>")
    for p in ps:
        a = p["anuncio"]
        pr = f"{a['precio']:,.0f} €".replace(",", ".") if a.get("precio") else "¿precio?"
        print(f"{p['id']:<36} {pr:>11}  {a.get('m2_construidos') or '?':>4} m²  {p.get('nombre')}")
        _faltan(p)


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pisos", description=f"Sistema de análisis de pisos ({VERSION})",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sp = ap.add_subparsers(dest="orden", required=True)

    p = sp.add_parser("analiza", help="crea/actualiza un piso desde la página guardada, texto o carpeta")
    p.add_argument("entrada")
    p.add_argument("--url")
    p.add_argument("--nombre")
    p.add_argument("--id")
    p.add_argument("--numero")
    p.add_argument("--numeros")
    p.add_argument("--planta")
    p.add_argument("--puerta")
    p.add_argument("--calle")
    p.add_argument("--sigla")
    p.add_argument("--sin-fotos", action="store_true")
    p.add_argument("--sin-catastro", action="store_true")
    p.add_argument("--sin-excel", action="store_true")
    p.set_defaults(f=cmd_analiza)

    p = sp.add_parser("nuevo")
    p.add_argument("nombre")
    p.add_argument("--url")
    p.add_argument("--id")
    p.set_defaults(f=cmd_nuevo)

    p = sp.add_parser("anuncio")
    p.add_argument("piso")
    p.add_argument("--html")
    p.add_argument("--texto")
    p.add_argument("--url")
    p.add_argument("--fotos-urls")
    p.add_argument("--plano", help="número de foto o archivo (imagen o PDF)")
    p.add_argument("--sin-fotos", action="store_true")
    p.set_defaults(f=cmd_anuncio)

    p = sp.add_parser("catastro")
    p.add_argument("piso")
    p.add_argument("--numero")
    p.add_argument("--numeros", help="rango de portales si el anuncio no da el número, p. ej. 31-45")
    p.add_argument("--planta")
    p.add_argument("--puerta")
    p.add_argument("--calle")
    p.add_argument("--sigla", help="CL calle, PS paseo, AV avenida, PZ plaza, GL glorieta, RD ronda…")
    p.add_argument("--sin-excel", action="store_true")
    p.set_defaults(f=cmd_catastro)

    p = sp.add_parser("pon", aliases=["manual"])
    p.add_argument("piso")
    p.add_argument("pares", nargs="+")
    p.add_argument("--sin-excel", action="store_true")
    p.set_defaults(f=cmd_pon)

    p = sp.add_parser("plano")
    p.add_argument("piso", nargs="?")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--no-abrir", action="store_true")
    p.set_defaults(f=cmd_plano)

    p = sp.add_parser("excel")
    p.add_argument("--sin-importar", action="store_true", help="no recuperar cambios hechos a mano en el Excel")
    p.set_defaults(f=cmd_excel)

    p = sp.add_parser("lista")
    p.set_defaults(f=cmd_lista)

    a = ap.parse_args(argv)
    DATOS.mkdir(parents=True, exist_ok=True)
    a.f(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
