"""Excel comparativo (comparativo.xlsx) con fórmulas vivas.

Hojas:
  Resumen     una fila por piso; todo lo calculado son fórmulas
  Supuestos   ITP, gastos, ahorro, hipoteca, precios de reforma, €/m² por barrio (editable)
  Pesos       criterios y pesos de la puntuación (editable)
  <un piso>   todos los datos, datos manuales (amarillo), desglose de reforma, enlaces y
              una tabla de cuota según ahorro y tipo de interés

Ida y vuelta: si editas en el Excel las celdas amarillas (datos manuales), la reforma,
los Supuestos o los Pesos, al regenerar (./pisos excel) esos cambios se copian antes a
los JSON, así no se pierden.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from . import modelo
from .util import DATOS, EXCEL, escribir_json, leer_json

# --------------------------------------------------------------------------- supuestos y pesos por defecto
SUPUESTOS = [
    # clave, etiqueta, valor, formato, nota
    ("ITP", "ITP (Madrid, vivienda usada)", 0.06, "pct", "6% en la Comunidad de Madrid para vivienda usada de más de 250.000 €"),
    ("GastosCompra", "Otros gastos de compra", 3500, "eur", "Notaría, registro, gestoría y tasación"),
    ("Ahorro", "Ahorro aportado", 250000, "eur", "Prueba entre 200.000 y 300.000 €"),
    ("FinMax", "Financiación máxima del banco (% del precio)", 0.80, "pct", "Lo habitual es el 80% del precio o de la tasación, lo menor"),
    ("Plazo", "Plazo de la hipoteca (años)", 30, "int", ""),
    ("TipoHipoteca", "Tipo de hipoteca", "Fija", "txt", "Fija o Variable"),
    ("TINFijo", "TIN fijo", 0.0275, "pct2", "Rango de ofertas: 2,10% – 3,00%"),
    ("Euribor", "Euríbor", 0.033, "pct2", "Solo para la variable"),
    ("Diferencial", "Diferencial (variable)", 0.006, "pct2", "Pon el de tu oferta"),
    ("TIN", "TIN aplicado", "=IF(TipoHipoteca=\"Variable\",Euribor+Diferencial,TINFijo)", "pct2", "Calculado"),
    ("EsfuerzoMax", "Cuota máxima sobre ingresos", 0.35, "pct", "El banco no quiere que la cuota pase del 35% de los ingresos netos"),
    ("RefIntegral", "Reforma integral (€/m² útil)", 1000, "eur", "Instalaciones, suelos, carpintería interior, cocina y baños"),
    ("RefParcial", "Actualización parcial (€/m² útil)", 400, "eur", "Suelos, pintura, puertas, electricidad parcial"),
    ("Arreglos", "Pintura y arreglos (piso reformado)", 4000, "eur", ""),
    ("BanoNuevo", "Segundo baño o aseo nuevo", 9000, "eur", "Si el piso tiene un solo baño (somos 4)"),
    ("CocinaNueva", "Cocina nueva", 14000, "eur", ""),
    ("VentanaUd", "Ventana nueva (unidad)", 900, "eur", "Aluminio con rotura de puente térmico o PVC"),
]

BARRIOS = [  # informe de Idealista, noviembre de 2026
    ("Arganzuela", 6373), ("Chopera", 5774), ("Acacias", 6305), ("Delicias", 6335), ("Legazpi", 6781),
]

PESOS = [
    # clave, criterio, peso, mejor si, columna de Resumen (clave), explicación
    ("precio", "Precio", 20, "menor", "precio", "Precio de venta"),
    ("eurm2", "€/m²", 10, "menor", "eurm2", "Precio por m² construido"),
    ("sol", "Sol en invierno (h el 21 dic)", 15, "mayor", "sol_dic", "Horas de sol directo de la mejor ventana"),
    ("ruido", "Ruido (1 muy ruidoso – 5 silencioso)", 20, "mayor", "ruido", "Tu nota tras la visita"),
    ("banos", "Nº de baños", 10, "mayor", "banos", ""),
    ("dorm", "m² del dormitorio más pequeño", 10, "mayor", "dorm_min", "Del plano editable"),
    ("reforma", "Reforma necesaria (€)", 10, "menor", "reforma", "Total del desglose de cada piso"),
    ("gastos", "Gastos fijos (€/mes)", 5, "menor", "gastos_mes", "Comunidad + IBI/12"),
]

DEF_SUP = {k: v for k, _e, v, _f, _n in SUPUESTOS}
DEF_PESOS = {k: {"peso": p, "mejor": m} for k, _n, p, m, _c, _e in PESOS}
ESTADO_SUP = DATOS / "supuestos.json"
SELLO = DATOS / ".excel_generado"

# --------------------------------------------------------------------------- estilos
AZUL = "1F4E79"
F_TIT = Font(bold=True, size=14, color=AZUL)
F_SEC = Font(bold=True, size=11, color="FFFFFF")
FILL_SEC = PatternFill("solid", fgColor=AZUL)
F_HEAD = Font(bold=True, color="FFFFFF")
FILL_HEAD = PatternFill("solid", fgColor="2F5597")
FILL_MAN = PatternFill("solid", fgColor="FFF2CC")
FILL_CALC = PatternFill("solid", fgColor="EAF1FB")
FILL_GRIS = PatternFill("solid", fgColor="F2F2F2")
F_LINK = Font(color="0563C1", underline="single")
F_MUT = Font(color="7F7F7F", italic=True, size=9)
BORDE = Border(bottom=Side(style="thin", color="D9D9D9"))
FMT = {"eur": '#,##0 "€"', "eur2": '#,##0.00 "€"', "pct": "0%", "pct2": "0.00%", "pct1": "+0.0%;-0.0%;0.0%",
       "int": "0", "m2": '0.0 "m²"', "h": '0.0 "h"', "txt": "@", "num1": "0.0"}


def _nombre_hoja(nombre: str, usados: set) -> str:
    n = re.sub(r"[\[\]:*?/\\']", "", nombre)[:28].strip()
    base, i = n, 2
    while n.lower() in usados:
        n = f"{base[:25]} {i}"
        i += 1
    usados.add(n.lower())
    return n


def _q(hoja: str) -> str:
    return "'" + hoja.replace("'", "''") + "'"


def _sino(v):
    if v is True:
        return "sí"
    if v is False:
        return "no"
    return v


# --------------------------------------------------------------------------- valores de cada piso
def sol_de_plano(pl: dict | None) -> dict:
    """Horas de sol de la mejor ventana el 21 de dic / mar / jun, desde plano.json."""
    if not pl or not pl.get("sol"):
        return {}
    out = {}
    for clave, mes in (("sol_dic", 11), ("sol_mar", 2), ("sol_jun", 5)):
        vals = [v[mes][0] for v in pl["sol"].values() if v and len(v) > mes]
        if vals:
            out[clave] = max(vals)
    return out


def reforma_por_defecto(piso: dict) -> list[dict]:
    """Partidas estimadas según el estado. 'precio' puede ser un nombre de Supuestos."""
    a = piso["anuncio"]
    est = (a.get("estado") or "").lower()
    out = []
    if "reformar" in est:
        out.append({"concepto": "Reforma integral", "cantidad": "=m2util", "unidad": "m²", "precio": "RefIntegral"})
    elif "reformado" in est or "nueva" in est:
        out.append({"concepto": "Pintura y arreglos", "cantidad": 1, "unidad": "ud", "precio": "Arreglos"})
    elif "buen estado" in est:
        out.append({"concepto": "Actualización parcial", "cantidad": "=m2util", "unidad": "m²", "precio": "RefParcial"})
    else:
        out.append({"concepto": "Por estimar (falta el estado en el anuncio)", "cantidad": 0, "unidad": "", "precio": 0})
    if (a.get("banos") or 0) == 1:
        out.append({"concepto": "Segundo baño o aseo", "cantidad": 1, "unidad": "ud", "precio": "BanoNuevo"})
    return out


# --------------------------------------------------------------------------- ida y vuelta Excel -> JSON
def _excel_editado() -> bool:
    if not EXCEL.exists():
        return False
    sello = SELLO.read_text().strip() if SELLO.exists() else ""
    try:
        return abs(float(sello) - EXCEL.stat().st_mtime) > 1.0
    except ValueError:
        return True


def importar_cambios(log=print) -> list[str]:
    """Copia a los JSON lo que hayas cambiado a mano en el Excel desde la última generación."""
    if not _excel_editado():
        return []
    try:
        wb = load_workbook(EXCEL)
    except Exception as e:  # noqa: BLE001
        log(f"No puedo leer {EXCEL.name} para recuperar tus cambios ({e}). Lo regenero desde los JSON.")
        return []
    cambios = []
    # Supuestos y Pesos
    sup = leer_json(ESTADO_SUP, {}) or {}
    if "Supuestos" in wb.sheetnames:
        ws = wb["Supuestos"]
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
            clave = row[5].value if len(row) > 5 else None   # columna F oculta con la clave
            if clave and clave in DEF_SUP and clave != "TIN":
                v = row[1].value
                if v is not None and sup.get("supuestos", {}).get(clave, DEF_SUP[clave]) != v:
                    sup.setdefault("supuestos", {})[clave] = v
                    cambios.append(f"Supuestos · {clave} = {v}")
            if clave and str(clave).startswith("barrio:"):
                b, v = row[0].value, row[1].value
                if b and v is not None and {**dict(BARRIOS), **sup.get("barrios", {})}.get(b) != v:
                    sup.setdefault("barrios", {})[b] = v
                    cambios.append(f"Supuestos · barrio {b} = {v}")
    if "Pesos" in wb.sheetnames:
        ws = wb["Pesos"]
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
            clave = row[5].value if len(row) > 5 else None
            if clave in {p[0] for p in PESOS}:
                peso, dir_ = row[1].value, row[2].value
                prev = sup.get("pesos", {}).get(clave, DEF_PESOS[clave])
                if prev.get("peso") != peso or prev.get("mejor") != dir_:
                    sup.setdefault("pesos", {})[clave] = {"peso": peso, "mejor": dir_}
                    cambios.append(f"Pesos · {clave} = {peso} ({dir_})")
    escribir_json(ESTADO_SUP, sup)
    # Datos manuales y reforma de cada piso
    for ws in wb.worksheets:
        if ws.title in ("Resumen", "Supuestos", "Pesos"):
            continue
        pid = ws["F1"].value
        if not pid or not (DATOS / pid / "piso.json").exists():
            continue
        piso = modelo.cargar(pid)
        tocado = False
        partidas = []
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
            clave = row[5].value if len(row) > 5 else None
            if not clave:
                continue
            if clave.startswith("manual."):
                k = clave.split(".", 1)[1]
                v = row[1].value
                auto = row[6].value if len(row) > 6 else None
                if isinstance(v, str) and not v.strip():
                    v = None
                if auto is not None and v == auto:
                    continue  # valor calculado, no lo convertimos en dato manual
                if k == "comunidad_incluye_calefaccion" and isinstance(v, str):
                    v = {"si": True, "sí": True, "no": False}.get(v.strip().lower(), v)
                if v != piso["manual"].get(k):
                    piso["manual"][k] = v
                    tocado = True
                    cambios.append(f"{pid} · {k} = {v}")
            elif clave == "reforma":
                c, cant, ud, pr = (row[i].value for i in range(4))
                if c:
                    partidas.append({"concepto": c, "cantidad": cant, "unidad": ud, "precio": pr})
        if partidas:
            # los precios =RefIntegral vuelven a ser nombres de Supuestos; la cantidad =$B$x, "=m2util"
            for p in partidas:
                pr, ca = p["precio"], p["cantidad"]
                if isinstance(pr, str) and re.fullmatch(r"=[A-Za-z]\w*", pr):
                    p["precio"] = pr[1:]
                if isinstance(ca, str) and ca.startswith("=") and "$B$" in ca:
                    p["cantidad"] = "=m2util"
            actual = piso.get("reforma") or reforma_por_defecto(piso)
            if _norm_part(partidas) != _norm_part(actual):
                piso["reforma"] = partidas
                tocado = True
                cambios.append(f"{pid} · reforma ({len(partidas)} partidas)")
        if tocado:
            modelo.guardar(piso)
    for c in cambios:
        log("  ← Excel: " + c)
    return cambios


def _norm_part(ps):
    return [(p.get("concepto"), str(p.get("cantidad")), p.get("unidad") or "", str(p.get("precio"))) for p in ps]


# --------------------------------------------------------------------------- generación
def generar(destino: Path = EXCEL, importar: bool = True, log=print) -> Path:
    if importar:
        importar_cambios(log)
    sup = leer_json(ESTADO_SUP, {}) or {}
    pisos = modelo.todos()
    wb = Workbook()
    wsR = wb.active
    wsR.title = "Resumen"
    wsS = wb.create_sheet("Supuestos")
    wsP = wb.create_sheet("Pesos")

    _hoja_supuestos(wb, wsS, sup)
    filas_pesos = _hoja_pesos(wsP, sup)

    usados = {"resumen", "supuestos", "pesos"}
    refs = []
    for piso in pisos:
        hoja = _nombre_hoja(piso.get("nombre") or piso["id"], usados)
        ws = wb.create_sheet(hoja)
        refs.append((piso, hoja, _hoja_piso(ws, piso)))

    _hoja_resumen(wsR, refs, filas_pesos)
    wb.calculation.fullCalcOnLoad = True
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    if destino == EXCEL:
        SELLO.parent.mkdir(parents=True, exist_ok=True)
        SELLO.write_text(str(destino.stat().st_mtime))
    log(f"Excel generado: {destino} ({len(pisos)} pisos)")
    return destino


def _sec(ws, fila, texto, ancho=5):
    for c in range(1, ancho + 1):
        ws.cell(fila, c).fill = FILL_SEC
    ws.cell(fila, 1, texto).font = F_SEC
    return fila + 1


def _hoja_supuestos(wb, ws, sup):
    vals = sup.get("supuestos", {})
    ws["A1"] = "Supuestos (cámbialos aquí: todo el Excel se recalcula)"
    ws["A1"].font = F_TIT
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 70
    ws.column_dimensions["F"].hidden = True
    f = _sec(ws, 3, "Compra e hipoteca", 3)
    dv = DataValidation(type="list", formula1='"Fija,Variable"', allow_blank=False)
    ws.add_data_validation(dv)
    for clave, etiqueta, defecto, fmt, nota in SUPUESTOS:
        if clave == "RefIntegral":
            f = _sec(ws, f + 1, "Precios de reforma (para el desglose de cada piso)", 3)
        v = vals.get(clave, defecto) if clave != "TIN" else defecto
        ws.cell(f, 1, etiqueta)
        c = ws.cell(f, 2, v)
        c.number_format = FMT[fmt]
        c.fill = FILL_CALC if clave == "TIN" else FILL_MAN
        ws.cell(f, 3, nota).font = F_MUT
        ws.cell(f, 6, clave)
        wb.defined_names[clave] = DefinedName(clave, attr_text=f"Supuestos!$B${f}")
        if clave == "TipoHipoteca":
            dv.add(c)
        f += 1
    f = _sec(ws, f + 1, "Precio medio por barrio (€/m², Idealista, noviembre 2026)", 3)
    ini = f
    barrios = dict(BARRIOS)
    barrios.update(sup.get("barrios", {}))
    for b, v in barrios.items():
        ws.cell(f, 1, b)
        c = ws.cell(f, 2, v)
        c.number_format = FMT["eur"]
        c.fill = FILL_MAN
        ws.cell(f, 6, f"barrio:{b}")
        f += 1
    # dejamos 6 filas libres para añadir barrios sin tocar fórmulas
    for _ in range(6):
        ws.cell(f, 2).fill = FILL_MAN
        ws.cell(f, 6, "barrio:")
        f += 1
    wb.defined_names["BarriosRef"] = DefinedName("BarriosRef", attr_text=f"Supuestos!$A${ini}:$B${f - 1}")
    ws.cell(f + 1, 1, "Celdas amarillas: editables. Si las cambias aquí, se conservan al regenerar el Excel.").font = F_MUT


def _hoja_pesos(ws, sup) -> dict:
    p_user = sup.get("pesos", {})
    ws["A1"] = "Criterio"
    for i, h in enumerate(["Criterio", "Peso", "Mejor si", "% del total", "Qué mide"], 1):
        c = ws.cell(1, i, h)
        c.font = F_HEAD
        c.fill = FILL_HEAD
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 10
    ws.column_dimensions["C"].width = 11
    ws.column_dimensions["D"].width = 12
    ws.column_dimensions["E"].width = 48
    ws.column_dimensions["F"].hidden = True
    dv = DataValidation(type="list", formula1='"mayor,menor"', allow_blank=False)
    ws.add_data_validation(dv)
    filas = {}
    n = len(PESOS)
    for i, (clave, nombre, peso, mejor, col, expl) in enumerate(PESOS, 2):
        u = p_user.get(clave, {})
        ws.cell(i, 1, nombre)
        c = ws.cell(i, 2, u.get("peso", peso))
        c.fill = FILL_MAN
        d = ws.cell(i, 3, u.get("mejor", mejor))
        d.fill = FILL_MAN
        dv.add(d)
        e = ws.cell(i, 4, f"=IF(SUM($B$2:$B${n + 1})=0,0,B{i}/SUM($B$2:$B${n + 1}))")
        e.number_format = FMT["pct"]
        ws.cell(i, 5, expl).font = F_MUT
        ws.cell(i, 6, clave)
        filas[clave] = i
    t = n + 2
    ws.cell(t, 1, "Total").font = Font(bold=True)
    ws.cell(t, 2, f"=SUM(B2:B{n + 1})").font = Font(bold=True)
    ws.cell(t + 2, 1, "Cómo se puntúa").font = Font(bold=True)
    ws.cell(t + 3, 1, "Cada criterio da de 0 a 10 puntos: 10 al mejor piso de la lista, 0 al peor y el resto en proporción. "
                      "Si falta el dato, o solo un piso lo tiene, 5 puntos. La puntuación final (0–10) es la media ponderada con estos pesos.").alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=t + 3, start_column=1, end_row=t + 3, end_column=5)
    ws.row_dimensions[t + 3].height = 45
    return filas


# Filas de la hoja de cada piso: (clave, etiqueta, valor, formato, tipo) ; tipo: dato / manual / calc
def _hoja_piso(ws, piso) -> dict:
    a, m, cat = piso["anuncio"], piso["manual"], piso.get("catastro") or {}
    inm = cat.get("inmueble") or {}
    pl = modelo.plano(piso["id"])
    rp = modelo.resumen_plano(pl)
    sol = {**sol_de_plano(pl)}
    ref: dict = {}
    carpeta_rel = f"datos/{piso['id']}"

    ws.column_dimensions["A"].width = 36
    ws.column_dimensions["B"].width = 26
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 12
    ws.column_dimensions["E"].width = 14
    ws.column_dimensions["F"].hidden = True
    ws.column_dimensions["G"].hidden = True
    ws["A1"] = piso.get("nombre") or piso["id"]
    ws["A1"].font = F_TIT
    ws["F1"] = piso["id"]
    ws["A2"] = "← Volver al Resumen"
    ws["A2"].hyperlink = "#Resumen!A1"
    ws["A2"].font = F_LINK

    f = 4

    def fila(clave, etiqueta, valor, fmt=None, tipo="dato", nota=None, auto=None):
        nonlocal f
        if auto is not None:
            ws.cell(f, 7, auto)
        ws.cell(f, 1, etiqueta)
        c = ws.cell(f, 2, valor)
        if fmt:
            c.number_format = FMT[fmt]
        c.alignment = Alignment(horizontal="left", wrap_text=isinstance(valor, str) and len(valor) > 40)
        if tipo == "manual":
            c.fill = FILL_MAN
            ws.cell(f, 6, f"manual.{clave}")
        elif tipo == "calc":
            c.fill = FILL_CALC
        if nota:
            ws.cell(f, 3, nota).font = F_MUT
        for col in range(1, 6):
            ws.cell(f, col).border = BORDE
        ref[clave] = f"$B${f}"
        f += 1
        return c

    f = _sec(ws, f, "Anuncio")
    c = fila("url", "Enlace", piso.get("url") or "")
    if piso.get("url"):
        c.hyperlink = piso["url"]
        c.font = F_LINK
    fila("direccion", "Dirección", a.get("direccion") or piso.get("nombre"))
    fila("barrio", "Barrio", a.get("barrio"))
    fila("distrito", "Distrito", a.get("distrito"))
    fila("precio", "Precio", a.get("precio"), "eur")
    hist = piso.get("historial_precio") or []
    if a.get("precio_anterior") or a.get("bajada_texto") or len(hist) > 1:
        txt = "; ".join(f"{h['fecha']}: {h['precio']:,.0f} €".replace(",", ".") for h in hist)
        if a.get("precio_anterior"):
            txt = (f"Antes {a['precio_anterior']:,.0f} €. ".replace(",", ".") + txt).strip()
        if a.get("bajada_texto"):
            txt = (txt + " " + a["bajada_texto"]).strip()
        fila("hist", "Cambios de precio", txt)
    fila("m2", "m² construidos", a.get("m2_construidos"), "int")
    fila("m2_utiles_anuncio", "m² útiles (anuncio)", a.get("m2_utiles"), "int")
    fila("m2_utiles_plano", "m² útiles (plano editable)", rp.get("m2_utiles"), "num1",
         nota="suma de estancias del estado actual" if rp else "aún sin plano")
    fila("m2util", "m² útiles para cálculos",
         f'=IF(ISNUMBER({ref["m2_utiles_plano"]}),{ref["m2_utiles_plano"]},'
         f'IF(ISNUMBER({ref["m2_utiles_anuncio"]}),{ref["m2_utiles_anuncio"]},'
         f'IF(ISNUMBER({ref["m2"]}),ROUND({ref["m2"]}*0.82,0),"")))', "num1", "calc",
         nota="plano > anuncio > 82% de los construidos")
    fila("hab", "Habitaciones", a.get("habitaciones") or rp.get("dormitorios"), "int")
    fila("banos", "Baños", a.get("banos"), "int")
    fila("planta", "Planta", a.get("planta"), None, nota=a.get("planta_texto"))
    fila("ext", "Exterior / interior", {True: "exterior", False: "interior"}.get(a.get("exterior")))
    fila("ascensor", "Ascensor", _sino(a.get("ascensor")))
    fila("anio", "Año de construcción", a.get("anio") or inm.get("anio"), "int")
    fila("estado", "Estado", a.get("estado"))
    fila("calefaccion", "Calefacción", a.get("calefaccion"))
    fila("aire", "Aire acondicionado", _sino(a.get("aire")))
    fila("trastero", "Trastero", _sino(a.get("trastero")))
    fila("garaje", "Garaje", _sino(a.get("garaje")))
    fila("orientacion", "Orientación", a.get("orientacion"))
    fila("conserje", "Conserje", _sino(a.get("conserje")))
    cert = " ".join(str(x) for x in (a.get("cert_consumo_letra"), a.get("cert_consumo") and f"{a['cert_consumo']} kWh/m² año") if x)
    emi = " ".join(str(x) for x in (a.get("cert_emisiones_letra"), a.get("cert_emisiones") and f"{a['cert_emisiones']} kg CO₂/m² año") if x)
    fila("cert", "Certificado energético (consumo)", cert or None)
    fila("cert_emi", "Certificado energético (emisiones)", emi or None)
    fila("anunciante", "Anunciante", a.get("anunciante"))
    fila("referencia", "Referencia", a.get("referencia"))
    fila("fecha", "Fecha del anuncio", a.get("fecha") or a.get("fecha_texto"))
    if a.get("descripcion"):
        c = fila("descripcion", "Descripción", a["descripcion"][:3000])
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=f - 1, start_column=2, end_row=f - 1, end_column=5)
        ws.row_dimensions[f - 1].height = min(400, 15 * (1 + len(a["descripcion"]) // 70))

    f = _sec(ws, f + 1, "Catastro")
    fila("rc", "Referencia catastral", inm.get("rc"), nota=None if cat.get("seguro", True) else "dudosa")
    if inm.get("rc"):
        ws.cell(f - 1, 2).hyperlink = ("https://www1.sedecatastro.gob.es/CYCBienInmueble/OVCConCiud.aspx?"
                                       f"del=28&mun=900&UrbRus=U&RefC={inm['rc']}")
        ws.cell(f - 1, 2).font = F_LINK
    fila("cat_dir", "Dirección en el Catastro", inm.get("direccion_catastro"))
    fila("cat_sup", "Superficie total (vivienda + comunes)", inm.get("superficie"), "int")
    fila("cat_viv", "· vivienda", inm.get("superficie_vivienda"), "int")
    fila("cat_com", "· elementos comunes", inm.get("superficie_comunes"), "int")
    fila("cat_cuota", "Cuota de participación (%)", inm.get("cuota"), "num1")
    fila("cat_anio", "Año (Catastro)", inm.get("anio"), "int")
    ed = cat.get("edificio") or {}
    fila("cat_plantas", "Plantas del edificio (máx.)", ed.get("plantas_max"), "int")
    co = cat.get("coordenadas") or {}
    if co:
        c = fila("coord", "Coordenadas", f"{co['lat']:.6f}, {co['lon']:.6f}")
        c.hyperlink = f"https://www.google.com/maps?q={co['lat']},{co['lon']}"
        c.font = F_LINK
    if cat.get("nota"):
        fila("cat_nota", "Nota", cat["nota"])
    if cat.get("candidatos") and not cat.get("seguro", True):
        fila("cat_cands", "Otros candidatos",
             "; ".join(f"{c.get('numero_portal')} {c.get('planta')}º{c.get('puerta')} ({c.get('superficie')} m²)"
                       for c in cat["candidatos"][:6]))

    f = _sec(ws, f + 1, "Datos manuales tras la visita (celdas amarillas, editables)")
    fila("comunidad_mes", "Comunidad (€/mes)", m.get("comunidad_mes"), "eur", "manual")
    fila("comunidad_incluye_calefaccion", "¿La comunidad incluye calefacción?", _sino(m.get("comunidad_incluye_calefaccion")), None, "manual")
    fila("ibi_anual", "IBI (€/año)", m.get("ibi_anual"), "eur", "manual")
    fila("portal", "Número del portal", m.get("portal"), None, "manual")
    fila("ruido", "Ruido (1 muy ruidoso – 5 silencioso)", m.get("ruido"), "int", "manual")
    fila("derramas", "Derramas", m.get("derramas"), None, "manual")
    fila("ite_iee", "ITE / IEE", m.get("ite_iee"), None, "manual")
    for k, et in (("sol_dic", "Horas de sol 21 dic (mejor ventana)"), ("sol_mar", "Horas de sol 21 mar"),
                  ("sol_jun", "Horas de sol 21 jun")):
        calc = m.get(k) is None and k in sol
        fila(k, et, m.get(k) if m.get(k) is not None else sol.get(k), "h", "manual",
             nota="calculado (plano)" if calc else None, auto=sol.get(k) if calc else None)
    c = fila("notas", "Notas", m.get("notas"), None, "manual")
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=f - 1, start_column=2, end_row=f - 1, end_column=5)
    ws.row_dimensions[f - 1].height = 60

    f = _sec(ws, f + 1, "Plano")
    fila("dorm_min", "m² del dormitorio más pequeño", rp.get("dormitorio_min"), "num1")
    fila("dorms_plano", "Dormitorios en el plano", rp.get("dormitorios"), "int")
    po = piso.get("plano_original")
    c = fila("plano_orig", "Plano original", po or "—")
    if po:
        c.hyperlink = f"{carpeta_rel}/{po}"
        c.font = F_LINK
    fila("editor", "Plano editable", f"./pisos plano {piso['id']}", nota="ejecútalo en el Terminal")

    # Reforma
    f = _sec(ws, f + 1, "Reforma estimada (desglose, editable)")
    for i, h in enumerate(["Concepto", "Cantidad", "Unidad", "€ / unidad", "Total"], 1):
        c = ws.cell(f, i, h)
        c.font = Font(bold=True)
        c.fill = FILL_GRIS
    f += 1
    partidas = piso.get("reforma") or reforma_por_defecto(piso)
    ini = f
    for p in list(partidas) + [None, None, None]:  # 3 filas libres para añadir partidas
        if p:
            ws.cell(f, 1, p.get("concepto"))
            cant = p.get("cantidad")
            if cant == "=m2util":
                cant = f"={ref['m2util']}"
            ws.cell(f, 2, cant).number_format = "0.0"
            ws.cell(f, 3, p.get("unidad"))
            pr = p.get("precio")
            if isinstance(pr, str) and re.fullmatch(r"[A-Za-z]\w*", pr):
                pr = f"={pr}"
            ws.cell(f, 4, pr).number_format = FMT["eur"]
        for col in range(1, 5):
            ws.cell(f, col).fill = FILL_MAN
        ws.cell(f, 5, f'=IF(AND(ISNUMBER(B{f}),ISNUMBER(D{f})),B{f}*D{f},0)').number_format = FMT["eur"]
        ws.cell(f, 6, "reforma")
        f += 1
    ws.cell(f, 1, "Total reforma").font = Font(bold=True)
    c = ws.cell(f, 5, f"=SUM(E{ini}:E{f - 1})")
    c.number_format = FMT["eur"]
    c.font = Font(bold=True)
    c.fill = FILL_CALC
    ref["reforma"] = f"$E${f}"
    f += 1
    ws.cell(f, 1, "Los precios que empiezan por = vienen de Supuestos. Añade partidas en las filas amarillas vacías.").font = F_MUT
    f += 1

    # Fotos
    f = _sec(ws, f + 1, "Fotos")
    fotos = piso.get("fotos") or []
    if not fotos:
        ws.cell(f, 1, "Sin fotos todavía").font = F_MUT
        f += 1
    for i, foto in enumerate(fotos):
        c = ws.cell(f + i // 5, 1 + i % 5, Path(foto).name)
        c.hyperlink = f"{carpeta_rel}/{foto}"
        c.font = F_LINK
    f += (len(fotos) + 4) // 5
    c = ws.cell(f, 1, "Abrir la carpeta del piso")
    c.hyperlink = carpeta_rel
    c.font = F_LINK
    f += 1

    # Sensibilidad de la cuota
    f = _sec(ws, f + 1, "Cuota mensual según ahorro y tipo fijo (precio + ITP + gastos + reforma)")
    tins = [0.021, 0.0275, 0.03]
    ahorros = [200000, 250000, 300000]
    ws.cell(f, 1, "Ahorro aportado  \\  TIN").font = Font(bold=True)
    for j, t in enumerate(tins):
        c = ws.cell(f, 2 + j, t)
        c.number_format = FMT["pct2"]
        c.font = Font(bold=True)
        c.fill = FILL_MAN
    coste = f"({ref['precio']}*(1+ITP)+GastosCompra+{ref['reforma']})"
    for i, ah in enumerate(ahorros, 1):
        c = ws.cell(f + i, 1, ah)
        c.number_format = FMT["eur"]
        c.fill = FILL_MAN
        for j in range(len(tins)):
            tcell = f"{L(2 + j)}${f}"
            acell = f"$A{f + i}"
            prest = f"MAX(0,MIN(FinMax*{ref['precio']},{coste}-{acell}))"
            ws.cell(f + i, 2 + j, f"=IF(ISNUMBER({ref['precio']}),PMT({tcell}/12,Plazo*12,-{prest}),\"\")").number_format = FMT["eur"]
    f += len(ahorros) + 1
    ws.cell(f, 1, "Cambia los valores amarillos para probar otros escenarios.").font = F_MUT
    ws.freeze_panes = "A4"
    return ref


COLS = [
    # clave, cabecera, ancho, formato
    ("piso", "Piso", 26, None), ("url", "Enlace", 9, None), ("direccion", "Dirección", 30, None),
    ("barrio", "Barrio", 12, None), ("precio", "Precio", 11, "eur"), ("m2", "m² constr.", 8, "int"),
    ("m2util", "m² útiles", 8, "num1"), ("eurm2", "€/m²", 8, "eur"), ("ref_barrio", "€/m² barrio", 9, "eur"),
    ("vs_barrio", "vs barrio", 8, "pct1"), ("hab", "Hab.", 5, "int"), ("banos", "Baños", 6, "int"),
    ("planta", "Planta", 6, None), ("ext", "Ext./int.", 8, None), ("anio", "Año", 6, "int"),
    ("estado", "Estado", 18, None), ("calefaccion", "Calefacción", 14, None),
    ("comunidad", "Comunidad €/mes", 10, "eur"), ("cert", "Certificado", 10, None),
    ("sol_dic", "Sol dic (h)", 7, "num1"), ("sol_mar", "Sol mar (h)", 7, "num1"), ("sol_jun", "Sol jun (h)", 7, "num1"),
    ("ruido", "Ruido (1-5)", 7, "int"), ("dorm_min", "Dorm. mín. m²", 8, "num1"),
    ("reforma", "Reforma est.", 11, "eur"), ("itp", "ITP", 10, "eur"), ("gastos", "Gastos compra", 9, "eur"),
    ("coste", "Coste total", 11, "eur"), ("prestamo", "Préstamo", 11, "eur"), ("entrada", "Entrada (dinero propio)", 12, "eur"),
    ("holgura", "Ahorro − entrada", 11, "eur"), ("cuota", "Cuota mensual", 10, "eur"),
    ("ingresos", "Ingresos netos necesarios /mes", 12, "eur"), ("gastos_mes", "Gastos fijos /mes", 10, "eur"),
    ("puntos", "Puntuación (0-10)", 10, "num1"),
]


def _hoja_resumen(ws, refs, filas_pesos):
    col = {k: i + 1 for i, (k, *_r) in enumerate(COLS)}
    n = len(refs)
    ult = n + 1
    # columnas auxiliares de puntuación, a la derecha
    aux0 = len(COLS) + 2
    for i, (clave, nombre, *_r) in enumerate(PESOS):
        col["pt_" + clave] = aux0 + i
    for k, cab, ancho, _fmt in COLS:
        c = ws.cell(1, col[k], cab)
        c.font = F_HEAD
        c.fill = FILL_HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[L(col[k])].width = ancho
    ws.cell(1, aux0 - 1).fill = PatternFill(None)
    ws.column_dimensions[L(aux0 - 1)].width = 3
    for i, (clave, nombre, *_r) in enumerate(PESOS):
        c = ws.cell(1, col["pt_" + clave], f"Nota {nombre.split(' (')[0]}")
        c.font = Font(bold=True, color="595959")
        c.fill = FILL_GRIS
        c.alignment = Alignment(wrap_text=True, horizontal="center")
        ws.column_dimensions[L(col["pt_" + clave])].width = 9
    ws.row_dimensions[1].height = 48

    def C(k, r):
        return f"{L(col[k])}{r}"

    for idx, (piso, hoja, ref) in enumerate(refs):
        r = idx + 2
        q = _q(hoja)

        def S(k):
            return f"{q}!{ref[k]}"

        def put(k, v):
            c = ws.cell(r, col[k], v)
            fmt = dict((a, d) for a, _b, _c, d in COLS).get(k)
            if fmt:
                c.number_format = FMT[fmt]
            return c

        c = put("piso", piso.get("nombre") or piso["id"])
        c.hyperlink = f"#{q}!A1"
        c.font = F_LINK
        if piso.get("url"):
            c = put("url", f'=HYPERLINK({S("url")},"anuncio")')
            c.font = F_LINK
        def vacio(k):
            return f'=IF({S(k)}="","",{S(k)})'
        put("direccion", vacio("direccion"))
        put("barrio", vacio("barrio"))
        put("precio", vacio("precio"))
        put("m2", vacio("m2"))
        put("m2util", vacio("m2util"))
        put("eurm2", f'=IF(AND(ISNUMBER({C("precio", r)}),ISNUMBER({C("m2", r)})),{C("precio", r)}/{C("m2", r)},"")')
        put("ref_barrio", f'=IFERROR(VLOOKUP({C("barrio", r)},BarriosRef,2,FALSE),"")')
        put("vs_barrio", f'=IF(AND(ISNUMBER({C("eurm2", r)}),ISNUMBER({C("ref_barrio", r)})),{C("eurm2", r)}/{C("ref_barrio", r)}-1,"")')
        put("hab", vacio("hab"))
        put("banos", vacio("banos"))
        put("planta", vacio("planta"))
        put("ext", vacio("ext"))
        put("anio", vacio("anio"))
        put("estado", vacio("estado"))
        put("calefaccion", vacio("calefaccion"))
        put("comunidad", vacio("comunidad_mes"))
        put("cert", vacio("cert"))
        put("sol_dic", vacio("sol_dic"))
        put("sol_mar", vacio("sol_mar"))
        put("sol_jun", vacio("sol_jun"))
        put("ruido", vacio("ruido"))
        put("dorm_min", vacio("dorm_min"))
        put("reforma", f"={S('reforma')}")
        P = C("precio", r)
        put("itp", f'=IF(ISNUMBER({P}),{P}*ITP,"")')
        put("gastos", "=GastosCompra")
        put("coste", f'=IF(ISNUMBER({P}),{P}+{C("itp", r)}+{C("gastos", r)}+{C("reforma", r)},"")')
        put("prestamo", f'=IF(ISNUMBER({P}),MAX(0,MIN(FinMax*{P},{C("coste", r)}-Ahorro)),"")')
        put("entrada", f'=IF(ISNUMBER({P}),{C("coste", r)}-{C("prestamo", r)},"")')
        put("holgura", f'=IF(ISNUMBER({P}),Ahorro-{C("entrada", r)},"")')
        put("cuota", f'=IF(ISNUMBER({C("prestamo", r)}),IF({C("prestamo", r)}>0,PMT(TIN/12,Plazo*12,-{C("prestamo", r)}),0),"")')
        put("ingresos", f'=IF(ISNUMBER({C("cuota", r)}),{C("cuota", r)}/EsfuerzoMax,"")')
        put("gastos_mes", f'=IF(AND({S("comunidad_mes")}="",{S("ibi_anual")}=""),"",N({S("comunidad_mes")})+N({S("ibi_anual")})/12)')
        # notas por criterio
        partes = []
        for clave, _nombre, _p, _m, colk, _e in PESOS:
            fp = filas_pesos[clave]
            x = C(colk, r)
            rng = f"${L(col[colk])}$2:${L(col[colk])}${ult}"
            f_ = (f'=IF(NOT(ISNUMBER({x})),5,IF(OR(COUNT({rng})<2,MAX({rng})=MIN({rng})),5,'
                  f'IF(Pesos!$C${fp}="menor",10*(MAX({rng})-{x})/(MAX({rng})-MIN({rng})),'
                  f'10*({x}-MIN({rng}))/(MAX({rng})-MIN({rng})))))')
            c = ws.cell(r, col["pt_" + clave], f_)
            c.number_format = "0.0"
            c.font = Font(color="595959")
            partes.append(f"{C('pt_' + clave, r)}*Pesos!$B${fp}")
        tot = f"SUM(Pesos!$B$2:$B${len(PESOS) + 1})"
        c = put("puntos", f"=IF({tot}=0,\"\",({'+'.join(partes)})/{tot})")
        c.font = Font(bold=True)
        for k in ("itp", "gastos", "coste", "prestamo", "entrada", "holgura", "cuota", "ingresos", "eurm2", "vs_barrio", "puntos"):
            ws.cell(r, col[k]).fill = FILL_CALC

    if n:
        ws.conditional_formatting.add(f"{C('puntos', 2)}:{C('puntos', ult)}",
                                      ColorScaleRule(start_type="num", start_value=0, start_color="F8696B",
                                                     mid_type="num", mid_value=5, mid_color="FFEB84",
                                                     end_type="num", end_value=10, end_color="63BE7B"))
        ws.conditional_formatting.add(f"{C('holgura', 2)}:{C('holgura', ult)}",
                                      CellIsRule(operator="lessThan", formula=["0"], font=Font(color="C00000", bold=True)))
        ws.conditional_formatting.add(f"{C('vs_barrio', 2)}:{C('vs_barrio', ult)}",
                                      CellIsRule(operator="lessThan", formula=["0"], font=Font(color="00703C")))
    nota = ult + 2
    ws.cell(nota, 1, "Azul claro: calculado con Supuestos. Rojo en «Ahorro − entrada»: no llega el ahorro. "
                     "La puntuación usa los pesos de la hoja Pesos; las notas por criterio están a la derecha.").font = F_MUT
    ws.cell(nota + 1, 1, "Pulsa el nombre de un piso para ver su hoja. Regenera con ./pisos excel (tus cambios en celdas amarillas se conservan).").font = F_MUT
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{L(len(COLS))}{max(ult, 2)}"
