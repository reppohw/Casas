"""Modelo de datos de un piso: una carpeta por piso en datos/<id>/.

datos/<id>/
  piso.json        todos los datos (anuncio, catastro, manuales, reforma, sol)
  plano.json       plano editable (lo crea y guarda el editor)
  anuncio/         página guardada, texto, capturas
  fotos/           fotos del anuncio
  plano/           plano original (imagen o PDF)
  catastro/        respuestas originales del Catastro (XML)
"""
from __future__ import annotations

import copy
from pathlib import Path

from .util import DATOS, ahora, escribir_json, leer_json, slug

# Campos que rellenas tú tras la visita (también se pueden editar en el Excel,
# en la hoja de cada piso, celdas amarillas).
MANUAL = {
    "comunidad_mes": None,           # € al mes
    "comunidad_incluye_calefaccion": None,  # sí / no
    "ibi_anual": None,               # € al año
    "portal": None,                  # número del portal si el anuncio no lo da
    "ruido": None,                   # 1 = muy ruidoso ... 5 = silencioso
    "derramas": None,                # texto o €
    "ite_iee": None,                 # favorable / desfavorable / pendiente
    "sol_dic": None, "sol_mar": None, "sol_jun": None,  # horas (la v2 las calcula)
    "notas": None,
}

ANUNCIO = {
    "titulo": None, "tipo": None, "direccion": None, "calle": None, "numero": None,
    "barrio": None, "distrito": None, "precio": None, "m2_construidos": None,
    "m2_utiles": None, "habitaciones": None, "banos": None, "planta": None,
    "planta_texto": None, "exterior": None, "ascensor": None, "anio": None,
    "estado": None, "calefaccion": None, "aire": None, "trastero": None,
    "garaje": None, "orientacion": None, "terraza": None, "conserje": None,
    "cert_consumo_letra": None, "cert_consumo": None,
    "cert_emisiones_letra": None, "cert_emisiones": None,
    "descripcion": None, "anunciante": None, "tipo_anunciante": None,
    "referencia": None, "fecha": None, "fecha_texto": None,
    "precio_anterior": None, "bajada_texto": None,
}


def carpeta(pid: str) -> Path:
    return DATOS / pid


def nuevo(nombre: str, url: str | None = None, pid: str | None = None) -> dict:
    pid = pid or slug(nombre)
    d = carpeta(pid)
    if (d / "piso.json").exists():
        return cargar(pid)
    for sub in ("anuncio", "fotos", "plano", "catastro"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    piso = {
        "id": pid,
        "nombre": nombre,
        "url": url,
        "creado": ahora(),
        "anuncio": copy.deepcopy(ANUNCIO),
        "historial_precio": [],
        "manual": copy.deepcopy(MANUAL),
        "catastro": {},
        "reforma": None,     # None = se estima según el estado; o lista de partidas
        "fotos": [],
        "plano_original": None,
        "fuentes": {},
    }
    guardar(piso)
    return piso


def cargar(pid: str) -> dict:
    p = leer_json(carpeta(pid) / "piso.json")
    if p is None:
        raise SystemExit(f"No existe el piso '{pid}'. Usa: ./pisos lista")
    # completar claves nuevas si el esquema crece
    for k, v in (("anuncio", ANUNCIO), ("manual", MANUAL)):
        p.setdefault(k, {})
        for kk, vv in v.items():
            p[k].setdefault(kk, vv)
    p.setdefault("historial_precio", [])
    p.setdefault("catastro", {})
    p.setdefault("fotos", [])
    p.setdefault("fuentes", {})
    p.setdefault("reforma", None)
    for sub in ("anuncio", "fotos", "plano", "catastro"):
        (carpeta(pid) / sub).mkdir(parents=True, exist_ok=True)
    return p


def guardar(piso: dict) -> None:
    piso["actualizado"] = ahora()
    escribir_json(carpeta(piso["id"]) / "piso.json", piso)


def todos() -> list[dict]:
    if not DATOS.exists():
        return []
    out = []
    for d in sorted(DATOS.iterdir()):
        if (d / "piso.json").exists():
            out.append(cargar(d.name))
    return out


def resolver(pid_o_parte: str) -> str:
    """Acepta el id completo o un trozo único ('torres' -> 'torres-miranda-2-8d')."""
    if (carpeta(pid_o_parte) / "piso.json").exists():
        return pid_o_parte
    s = slug(pid_o_parte)
    c = [p["id"] for p in todos() if s in p["id"]]
    if len(c) == 1:
        return c[0]
    if not c:
        raise SystemExit(f"No encuentro ningún piso que coincida con '{pid_o_parte}'.")
    raise SystemExit(f"'{pid_o_parte}' coincide con varios: {', '.join(c)}")


def plano(pid: str) -> dict | None:
    return leer_json(carpeta(pid) / "plano.json")


def resumen_plano(pl: dict | None) -> dict:
    """m² útiles y dormitorio más pequeño a partir de las estancias del estado actual."""
    if not pl:
        return {}
    est = pl.get("estancias") or []
    if not est:
        return {}
    import re
    tot = sum(e["w"] * e["h"] for e in est)
    dorm = [e["w"] * e["h"] for e in est if re.match(r"(?i)\s*(hab|dorm)", e.get("name", ""))]
    banos = [e for e in est if re.match(r"(?i)\s*(baño|bano|aseo)", e.get("name", ""))]
    return {
        "m2_utiles": round(tot, 1),
        "dormitorios": len(dorm),
        "dormitorio_min": round(min(dorm), 1) if dorm else None,
        "banos_plano": len(banos),
    }


def faltan(piso: dict) -> list[str]:
    """Lo que le falta a un piso para estar completo."""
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
    pl = plano(piso["id"])
    if not resumen_plano(pl):
        f.append("plano calcado (m² útiles)")
    if m.get("comunidad_mes") is None:
        f.append("comunidad")
    if m.get("ruido") is None:
        f.append("ruido")
    return f
