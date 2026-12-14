"""Consultas a la Sede Electrónica del Catastro (servicios públicos, sin clave).

  Consulta_DNPLOC  inmuebles por dirección (calle, número, planta, puerta)
  Consulta_DNPRC   datos de un inmueble por referencia catastral (20 caracteres)
  Consulta_CPMRC   coordenadas de una parcela (14 caracteres)
  ConsultaVia      nombres de vía parecidos (por si la calle no se encuentra)
  WFS INSPIRE BU   huella del edificio y número de plantas por parte (EPSG:25830)

Las respuestas originales se guardan en datos/<id>/catastro/ para poder repasarlas.
"""
from __future__ import annotations

import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from .util import numero_es, sin_acentos

BASE = "https://ovc.catastro.meh.es/ovcservweb/OVCSWLocalizacionRC"
WFS = "https://ovc.catastro.meh.es/INSPIRE/wfsBU.aspx"
PAUSA = 0.4   # segundos entre peticiones, para no cargar el servicio


class ErrorCatastro(Exception):
    pass


# --------------------------------------------------------------------------- red
def _get(url: str, params: dict, guardar: Path | None = None) -> str:
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    full = f"{url}?{q}"
    req = urllib.request.Request(full, headers={"User-Agent": "pisos-madrid/1 (uso personal)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        txt = r.read().decode("utf-8", errors="replace")
    if guardar:
        guardar.parent.mkdir(parents=True, exist_ok=True)
        guardar.write_text(txt, encoding="utf-8")
    time.sleep(PAUSA)
    return txt


# --------------------------------------------------------------------------- XML sin espacios de nombres
def _raiz(xml: str) -> ET.Element:
    r = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    for e in r.iter():
        if isinstance(e.tag, str) and "}" in e.tag:
            e.tag = e.tag.split("}", 1)[1]
    return r


def _t(e: ET.Element | None, path: str) -> str | None:
    if e is None:
        return None
    x = e.find(path)
    return x.text.strip() if x is not None and x.text else None


def _errores(r: ET.Element) -> list[str]:
    return [(_t(e, "des") or "") for e in r.iter("err")]


def _rc(e: ET.Element) -> str:
    """<rc><pc1/><pc2/><car/><cc1/><cc2/></rc> -> RC de 20 caracteres."""
    return "".join(_t(e, k) or "" for k in ("pc1", "pc2", "car", "cc1", "cc2"))


def _loint(e: ET.Element) -> dict:
    li = e.find(".//loint")
    return {"escalera": _t(li, "es"), "planta": _t(li, "pt"), "puerta": _t(li, "pu")}


def _dir(e: ET.Element) -> dict:
    d = e.find(".//dir")
    return {"tipo_via": _t(d, "tv"), "via": _t(d, "nv"), "numero": _t(d, "pnp"),
            "cp": _t(e, ".//dp")}


# --------------------------------------------------------------------------- parsers (separados para poder probarlos)
def parse_dnp(xml: str) -> dict:
    """Respuesta de Consulta_DNPLOC o Consulta_DNPRC.

    Devuelve {'lista': [...]} si hay varios inmuebles o {'inmueble': {...}} si es uno.
    """
    r = _raiz(xml)
    errs = _errores(r)
    if errs and not r.findall(".//rcdnp") and r.find(".//bico") is None:
        raise ErrorCatastro("; ".join(errs))
    lista = []
    for rc in r.iter("rcdnp"):
        lista.append({"rc": _rc(rc.find("rc")), **_loint(rc), **_dir(rc)})
    if lista:
        return {"lista": lista}
    bi = r.find(".//bico/bi")
    if bi is None:
        raise ErrorCatastro("Respuesta del Catastro sin inmuebles")
    deb = bi.find("debi")
    inm = {
        "rc": _rc(bi.find("idbi/rc")),
        "direccion_catastro": _t(bi, "ldt"),
        "uso": _t(deb, "luso"),
        "superficie": numero_es(_t(deb, "sfc")),
        "cuota": numero_es(_t(deb, "cpt")),
        "anio": numero_es(_t(deb, "ant")),
        **_loint(bi), **_dir(bi),
        "construcciones": [],
    }
    for c in r.iter("cons"):
        inm["construcciones"].append({
            "uso": _t(c, "lcd"),
            "superficie": numero_es(_t(c, ".//stl")),
            **_loint(c),
        })
    viv = [c["superficie"] for c in inm["construcciones"] if c["uso"] and "VIVIENDA" in c["uso"].upper() and c["superficie"]]
    com = [c["superficie"] for c in inm["construcciones"] if c["uso"] and "COMUN" in sin_acentos(c["uso"]).upper() and c["superficie"]]
    inm["superficie_vivienda"] = sum(viv) if viv else None
    inm["superficie_comunes"] = sum(com) if com else None
    return {"inmueble": inm}


def parse_coordenadas(xml: str) -> dict:
    r = _raiz(xml)
    errs = _errores(r)
    x, y = _t(r, ".//geo/xcen"), _t(r, ".//geo/ycen")
    if x is None or y is None:
        raise ErrorCatastro("; ".join(errs) or "Sin coordenadas")
    return {"lon": float(x), "lat": float(y), "srs": _t(r, ".//geo/srs")}


def parse_vias(xml: str) -> list[dict]:
    r = _raiz(xml)
    out = []
    for c in r.iter("calle"):
        out.append({"tipo_via": _t(c, ".//tv"), "via": _t(c, ".//nv")})
    return out


def parse_wfs(xml: str) -> list[dict]:
    """Partes del edificio (BuildingPart): plantas sobre rasante y polígono en EPSG:25830."""
    r = _raiz(xml)
    partes = []
    for bp in r.iter("BuildingPart"):
        pid = None
        for k, v in bp.attrib.items():
            if k.endswith("id"):
                pid = v
        plantas = _t(bp, ".//numberOfFloorsAboveGround")
        bajo = _t(bp, ".//numberOfFloorsBelowGround")
        anillos = []
        for pl in bp.iter("posList"):
            v = [float(x) for x in (pl.text or "").split()]
            anillos.append([[v[i], v[i + 1]] for i in range(0, len(v) - 1, 2)])
        partes.append({"id": pid, "plantas": int(plantas) if plantas else None,
                       "sotanos": int(bajo) if bajo else None, "poligono": anillos[0] if anillos else [],
                       "huecos": anillos[1:]})
    return partes


# --------------------------------------------------------------------------- consultas
def _prov_mun(prov="MADRID", mun="MADRID"):
    return {"Provincia": prov, "Municipio": mun}


def dnploc(calle: str, numero, planta="", puerta="", sigla="CL", carpeta: Path | None = None) -> dict:
    calle = sin_acentos(calle).upper().strip()
    pl = _norm_planta(planta)
    params = {**_prov_mun(), "Sigla": sigla, "Calle": calle, "Numero": str(numero),
              "Bloque": "", "Escalera": "", "Planta": pl, "Puerta": puerta or ""}
    nombre = f"dnploc_{sigla}_{calle.replace(' ', '_')}_{numero}_{pl or 'todas'}_{puerta or ''}.xml"
    xml = _get(f"{BASE}/OVCCallejero.asmx/Consulta_DNPLOC", params, carpeta / nombre if carpeta else None)
    return parse_dnp(xml)


def dnprc(rc: str, carpeta: Path | None = None) -> dict:
    xml = _get(f"{BASE}/OVCCallejero.asmx/Consulta_DNPRC",
               {"Provincia": "", "Municipio": "", "RC": rc},
               carpeta / f"dnprc_{rc}.xml" if carpeta else None)
    return parse_dnp(xml)["inmueble"]


def coordenadas(rc: str, carpeta: Path | None = None) -> dict:
    xml = _get(f"{BASE}/OVCCoordenadas.asmx/Consulta_CPMRC",
               {"Provincia": "", "Municipio": "", "SRS": "EPSG:4326", "RC": rc[:14]},
               carpeta / f"coord_{rc[:14]}.xml" if carpeta else None)
    return parse_coordenadas(xml)


def vias(nombre: str, carpeta: Path | None = None) -> list[dict]:
    nombre = sin_acentos(nombre).upper()
    xml = _get(f"{BASE}/OVCCallejero.asmx/ConsultaVia",
               {**_prov_mun(), "TipoVia": "", "NombreVia": nombre},
               carpeta / f"vias_{nombre.replace(' ', '_')}.xml" if carpeta else None)
    return parse_vias(xml)


def edificio(rc: str, carpeta: Path | None = None) -> list[dict]:
    rc14 = rc[:14]
    url = (f"{WFS}?service=wfs&version=2&request=getfeature&STOREDQUERIE_ID=GetBuildingPartByParcel"
           f"&refcat={rc14}&srsname=EPSG::25830")
    req = urllib.request.Request(url, headers={"User-Agent": "pisos-madrid/1 (uso personal)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        xml = r.read().decode("utf-8", errors="replace")
    if carpeta:
        (carpeta / f"edificio_{rc14}.gml").write_text(xml, encoding="utf-8")
    time.sleep(PAUSA)
    return parse_wfs(xml)


def _norm_planta(p) -> str:
    """Planta como la quiere el Catastro: '08', '03', 'BJ'... ('' = todas)."""
    if p in (None, ""):
        return ""
    if isinstance(p, (int, float)) or re.fullmatch(r"-?\d+", str(p)):
        n = int(p)
        return "BJ" if n == 0 else (f"{n:02d}" if n > 0 else f"-{abs(n):d}")
    return str(p).upper()


def _num_rango(s: str) -> list[str]:
    """'31-45' -> ['31',...,'45'] ; '31,33,37' -> [...] ; '37' -> ['37']"""
    out = []
    for parte in str(s).split(","):
        parte = parte.strip()
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", parte)
        if m:
            out += [str(i) for i in range(int(m.group(1)), int(m.group(2)) + 1)]
        elif parte:
            out.append(parte)
    return out


# --------------------------------------------------------------------------- identificación
def candidatos(calle: str, numeros, planta, sigla="CL", m2=None, carpeta: Path | None = None,
               log=print) -> list[dict]:
    """Viviendas de esa planta en esos portales, ordenadas por lo bien que encaja la superficie.

    Sirve cuando el anuncio no da el número o la puerta (así salió Batalla del Salado 37, 3ºA o 3ºC).
    """
    out = []
    for num in _num_rango(numeros) if isinstance(numeros, str) else numeros:
        try:
            r = dnploc(calle, num, planta, "", sigla, carpeta)
        except ErrorCatastro as e:
            log(f"  {calle} {num}: {e}")
            continue
        except Exception as e:  # noqa: BLE001
            log(f"  {calle} {num}: error de red ({e})")
            continue
        lista = r.get("lista") or [r["inmueble"]]
        for it in lista:
            if "superficie" not in it:
                try:
                    it = {**it, **dnprc(it["rc"], carpeta)}
                except Exception as e:  # noqa: BLE001
                    log(f"  {it['rc']}: {e}")
                    continue
            if it.get("uso") and "residencial" not in it["uso"].lower():
                continue
            it["numero_portal"] = num
            out.append(it)
        log(f"  {calle} {num}: {len(lista)} inmueble(s) en planta {planta or 'todas'}")
    if m2:
        for it in out:
            it["diferencia_m2"] = round(abs((it.get("superficie") or 0) - m2), 1)
        out.sort(key=lambda i: i["diferencia_m2"])
    return out


def resolver_piso(piso: dict, carpeta: Path, numero=None, numeros=None, planta=None, puerta=None,
                  calle=None, sigla=None, log=print) -> dict:
    """Rellena piso['catastro'] con el mejor dato disponible.

    1) Con número, planta y puerta: consulta directa.
    2) Con número y planta: todas las viviendas de la planta, ordenadas por superficie.
    3) Sin número: recorre el rango de portales que le des (--numeros 31-45).
    """
    a = piso["anuncio"]
    man = piso.get("manual", {})
    calle = calle or a.get("calle")
    sigla = sigla or a.get("sigla") or "CL"
    numero = numero or man.get("portal") or a.get("numero")
    planta = a.get("planta") if planta is None else planta
    m2 = a.get("m2_construidos")
    if not calle:
        raise ErrorCatastro("Falta la calle (anuncio.calle o --calle)")

    cat: dict = {"consultado": time.strftime("%Y-%m-%d"), "calle": calle, "sigla": sigla}

    if numero and planta not in (None, "") and puerta:
        try:
            r = dnploc(calle, numero, planta, puerta, sigla, carpeta)
        except ErrorCatastro as e:
            sug = _sugerir_via(calle, carpeta)
            raise ErrorCatastro(f"{e}{sug}") from None
        inm = r.get("inmueble") or dnprc(r["lista"][0]["rc"], carpeta)
        cat.update(inmueble=inm, candidatos=[], seguro=True)
    else:
        nums = [numero] if numero else (_num_rango(numeros) if numeros else [])
        if not nums:
            raise ErrorCatastro("El anuncio no da el número del portal. Pásame un rango: --numeros 31-45 "
                                "(o el número exacto con --numero si lo sabes).")
        try:
            cands = candidatos(calle, nums, planta, sigla, m2, carpeta, log)
        except ErrorCatastro as e:
            raise ErrorCatastro(f"{e}{_sugerir_via(calle, carpeta)}") from None
        if not cands:
            raise ErrorCatastro(f"No hay viviendas en {calle} {','.join(map(str, nums))} planta {planta}."
                                + _sugerir_via(calle, carpeta))
        cat["candidatos"] = [
            {k: c.get(k) for k in ("rc", "numero_portal", "planta", "puerta", "escalera", "superficie",
                                   "superficie_vivienda", "superficie_comunes", "anio", "cuota", "diferencia_m2")}
            for c in cands[:8]
        ]
        mejor = cands[0]
        empatados = [c for c in cands if m2 and abs((c.get("superficie") or 0) - (mejor.get("superficie") or 0)) < 0.5]
        cat["inmueble"] = mejor
        cat["seguro"] = len(empatados) <= 1 and (not m2 or mejor.get("diferencia_m2", 99) <= 3)
        if len(empatados) > 1:
            cat["nota"] = ("Varias viviendas encajan igual: "
                           + ", ".join(f"{c.get('numero_portal')} {c.get('planta')}º{c.get('puerta')}" for c in empatados)
                           + ". Confírmalo en la visita y fija la puerta con --puerta.")
    inm = cat["inmueble"]
    try:
        cat["coordenadas"] = coordenadas(inm["rc"], carpeta)
    except Exception as e:  # noqa: BLE001
        log(f"  Coordenadas: {e}")
    try:
        partes = edificio(inm["rc"], carpeta)
        cat["edificio"] = {
            "partes": len(partes),
            "plantas_max": max((p["plantas"] or 0) for p in partes) if partes else None,
            "archivo": f"catastro/edificio_{inm['rc'][:14]}.gml",
        }
    except Exception as e:  # noqa: BLE001
        log(f"  Huella del edificio: {e}")
    return cat


def _sugerir_via(calle: str, carpeta: Path | None) -> str:
    try:
        palabra = max(sin_acentos(calle).upper().split(), key=len)
        v = vias(palabra, carpeta)
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    return "\n  Vías parecidas en el Catastro: " + "; ".join(f"{x['tipo_via']} {x['via']}" for x in v[:10]) + \
           "\n  Repite con --calle \"NOMBRE EXACTO\" --sigla XX"
