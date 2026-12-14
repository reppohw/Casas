"""Informe en una sola página HTML (informe.html) con todos los pisos.

Lleva dentro los datos, los planos y las imágenes de fondo, así que se puede abrir sin
conexión, mandar por correo o publicar. Se regenera con ./pisos informe.
"""
from __future__ import annotations

import base64
import json
import mimetypes
from datetime import date

from . import VERSION, modelo
from .excel import BARRIOS, DEF_PESOS, DEF_SUP, ESTADO_SUP, PESOS, SUPUESTOS, reforma_por_defecto, sol_de_plano
from .util import EDITOR, ROOT, leer_json

REPO = "https://github.com/reppohw/Casas/tree/claude/determined-feynman-dd6hh6"
INFORME = ROOT / "informe.html"


def _m2util(piso, rp):
    a = piso["anuncio"]
    if rp.get("m2_utiles"):
        return rp["m2_utiles"]
    if a.get("m2_utiles"):
        return a["m2_utiles"]
    if a.get("m2_construidos"):
        return round(a["m2_construidos"] * 0.82)
    return None


def _reforma(piso, sup, m2u):
    out = []
    for p in piso.get("reforma") or reforma_por_defecto(piso):
        cant, pr = p.get("cantidad"), p.get("precio")
        if cant == "=m2util":
            cant = m2u or 0
        elif isinstance(cant, str):
            cant = 0
        nombre_pr = pr if isinstance(pr, str) else None
        if isinstance(pr, str):
            pr = sup.get(pr, 0)
        cant, pr = cant or 0, pr or 0
        out.append({"concepto": p.get("concepto"), "cantidad": cant, "unidad": p.get("unidad") or "",
                    "precio": pr, "total": round(cant * pr), "de": nombre_pr})
    return out


def _datos() -> dict:
    s_user = leer_json(ESTADO_SUP, {}) or {}
    sup = {**DEF_SUP, **s_user.get("supuestos", {})}
    sup.pop("TIN", None)
    pesos = [{"clave": k, "nombre": n, "peso": s_user.get("pesos", {}).get(k, DEF_PESOS[k])["peso"],
              "mejor": s_user.get("pesos", {}).get(k, DEF_PESOS[k])["mejor"], "col": c, "expl": e}
             for k, n, _p, _m, c, e in PESOS]
    barrios = {**dict(BARRIOS), **s_user.get("barrios", {})}
    pisos = []
    for p in modelo.todos():
        pl = modelo.plano(p["id"])
        rp = modelo.resumen_plano(pl)
        m2u = _m2util(p, rp)
        ref = _reforma(p, sup, m2u)
        m = p["manual"]
        sol = sol_de_plano(pl)
        if pl and (pl.get("fondo") or {}).get("src", "").startswith(("plano/", "fotos/")):
            f = modelo.carpeta(p["id"]) / pl["fondo"]["src"]
            if f.exists() and f.stat().st_size < 3_000_000:
                mime = mimetypes.guess_type(f.name)[0] or "image/jpeg"
                pl = {**pl, "fondo": {**pl["fondo"], "src": f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()}}
        cat = p.get("catastro") or {}
        pisos.append({
            "id": p["id"], "nombre": p.get("nombre"), "url": p.get("url"), "anuncio": p["anuncio"],
            "manual": m, "historial": p.get("historial_precio") or [],
            "catastro": {k: cat.get(k) for k in ("inmueble", "seguro", "nota", "candidatos", "coordenadas", "edificio")},
            "reforma": ref, "reforma_total": sum(r["total"] for r in ref), "m2util": m2u,
            "dorm_min": rp.get("dormitorio_min"), "sol": {k: (m.get(k) if m.get(k) is not None else sol.get(k))
                                                          for k in ("sol_dic", "sol_mar", "sol_jun")},
            "faltan": modelo.faltan(p), "fotos": len(p.get("fotos") or []), "plano": pl,
        })
    return {"generado": date.today().isoformat(), "version": VERSION, "supuestos": sup,
            "etiquetas": {k: e for k, e, *_r in SUPUESTOS}, "pesos": pesos, "barrios": barrios,
            "pisos": pisos, "repo": REPO}


def generar(destino=INFORME, log=print):
    plantilla = (EDITOR / "informe.html").read_text(encoding="utf-8")
    js = json.dumps(_datos(), ensure_ascii=False).replace("</", "<\\/")
    html = plantilla.replace("/*__DATOS__*/null", js)
    destino.write_text(html, encoding="utf-8")
    log(f"Informe generado: {destino} ({destino.stat().st_size // 1024} KB). Ábrelo con doble clic.")
    return destino
