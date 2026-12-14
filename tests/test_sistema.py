"""Pruebas del sistema (sin red). Ejecuta:  python3 -m pytest -q"""
import json
import os
import shutil
import sys
import threading
import urllib.request
from datetime import date
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def raiz(tmp_path, monkeypatch):
    """Copia los datos de prueba a una carpeta temporal y apunta el sistema a ella."""
    shutil.copytree(REPO / "datos", tmp_path / "datos", ignore=shutil.ignore_patterns(".excel_generado"))
    (tmp_path / "editor").symlink_to(REPO / "editor")
    monkeypatch.setenv("PISOS_ROOT", str(tmp_path))
    for m in [m for m in sys.modules if m.startswith("pisoslib")]:
        del sys.modules[m]
    sys.path.insert(0, str(REPO))
    yield tmp_path
    for m in [m for m in sys.modules if m.startswith("pisoslib")]:
        del sys.modules[m]


# ------------------------------------------------------------------ anuncio
def test_extraer_html():
    from pisoslib import anuncio
    html = (FIX / "idealista_ejemplo.html").read_text()
    d = anuncio.extraer(anuncio.html_a_texto(html), html, hoy=date(2026, 12, 14))
    assert d["precio"] == 535000
    assert d["precio_anterior"] == 560000
    assert d["m2_construidos"] == 98 and d["m2_utiles"] == 84
    assert d["habitaciones"] == 3 and d["banos"] == 2
    assert d["planta"] == 5 and d["exterior"] is True and d["ascensor"] is True
    assert d["anio"] == 1968
    assert d["estado"] == "buen estado (reformado)"
    assert d["calefaccion"] == "central"
    assert d["aire"] is True and d["trastero"] is True and d["conserje"] is True
    assert d["cert_consumo_letra"] == "E" and d["cert_consumo"] == 182
    assert d["cert_emisiones_letra"] == "D" and d["cert_emisiones"] == 38
    assert d["calle"] == "EJEMPLO" and d["numero"] == "12" and d["sigla"] == "CL"
    assert d["barrio"] == "Acacias" and d["distrito"] == "Arganzuela"
    assert d["anunciante"] == "Inmobiliaria Ejemplo"
    assert d["referencia"] == "REF-1234"
    assert d["fecha"] == "2026-11-03"
    assert "Ha bajado" in d["bajada_texto"]


def test_extraer_texto_de_chrome():
    from pisoslib import anuncio
    t = (FIX / "idealista_texto.txt").read_text()
    d = anuncio.extraer(t, hoy=date(2026, 12, 14))
    assert d["precio"] == 549000
    assert d["sigla"] == "PS" and d["calle"] == "SANTA MARIA DE LA CABEZA" and "numero" not in d
    assert d["barrio"] == "Acacias"
    assert d["m2_construidos"] == 114 and d["banos"] == 1 and d["planta"] == 4
    assert d["cert_consumo_letra"] == "E" and d["cert_consumo"] == 180
    assert d["anunciante"] == "Particular"
    assert d["referencia"] == "98765432"
    assert d["fecha"] == "2026-12-09"
    assert d["estado"] == "buen estado (reformado)"


def test_fotos_y_plano():
    from pisoslib import anuncio
    info = anuncio.urls_fotos((FIX / "idealista_ejemplo.html").read_text())
    assert len(info) == 3
    assert [i["plano"] for i in info] == [False, False, True]
    assert all("XL" in i["url"] for i in info)


def test_direccion():
    from pisoslib.anuncio import separar_direccion as s
    assert s("Calle de la Batalla del Salado, 37") == {"sigla": "CL", "tipo_via": "calle", "calle": "BATALLA DEL SALADO", "numero": "37"}
    assert s("Paseo de Santa María de la Cabeza")["calle"] == "SANTA MARIA DE LA CABEZA"
    assert s("Glorieta de Embajadores, 2")["sigla"] == "GL"


# ------------------------------------------------------------------ catastro
def test_catastro_parsers():
    from pisoslib import catastro as c
    r = c.parse_dnp((FIX / "dnploc_lista.xml").read_text())
    assert [x["rc"] for x in r["lista"]] == ["1234501VK4713S0010AB", "1234501VK4713S0012CD"]
    assert r["lista"][0]["planta"] == "03" and r["lista"][0]["puerta"] == "A" and r["lista"][0]["numero"] == "37"
    inm = c.parse_dnp((FIX / "dnprc_uno.xml").read_text())["inmueble"]
    assert inm["rc"] == "0824111VK4702D0043KR"
    assert (inm["superficie"], inm["superficie_vivienda"], inm["superficie_comunes"]) == (110, 99, 11)
    assert inm["cuota"] == 1.53 and inm["anio"] == 1965
    with pytest.raises(c.ErrorCatastro, match="NO EXISTE"):
        c.parse_dnp((FIX / "dnploc_error.xml").read_text())
    co = c.parse_coordenadas((FIX / "coord.xml").read_text())
    assert round(co["lat"], 3) == 40.398 and round(co["lon"], 3) == -3.698
    partes = c.parse_wfs((FIX / "wfs.gml").read_text())
    assert partes[0]["plantas"] == 10 and len(partes[0]["poligono"]) == 5
    assert c._norm_planta(3) == "03" and c._norm_planta(0) == "BJ"
    assert c._num_rango("35-37,41") == ["35", "36", "37", "41"]


def test_catastro_identifica_por_superficie(monkeypatch, tmp_path):
    """Sin puerta: lista la planta y se queda con la vivienda cuya superficie encaja."""
    from pisoslib import catastro as c
    lista = (FIX / "dnploc_lista.xml").read_text()
    sup = {"1234501VK4713S0010AB": 112, "1234501VK4713S0012CD": 87}

    def falso_get(url, params, guardar=None):
        if url.endswith("Consulta_DNPLOC"):
            return lista
        if url.endswith("Consulta_DNPRC"):
            rc = params["RC"]
            return (FIX / "dnprc_uno.xml").read_text().replace("<sfc>110</sfc>", f"<sfc>{sup[rc]}</sfc>").replace(
                "<pc1>0824111</pc1><pc2>VK4702D</pc2><car>0043</car><cc1>K</cc1><cc2>R</cc2>",
                f"<pc1>{rc[:7]}</pc1><pc2>{rc[7:14]}</pc2><car>{rc[14:18]}</car><cc1>{rc[18]}</cc1><cc2>{rc[19]}</cc2>")
        if url.endswith("Consulta_CPMRC"):
            return (FIX / "coord.xml").read_text()
        raise AssertionError(url)

    monkeypatch.setattr(c, "_get", falso_get)
    monkeypatch.setattr(c, "edificio", lambda rc, carpeta=None: c.parse_wfs((FIX / "wfs.gml").read_text()))
    piso = {"anuncio": {"calle": "BATALLA DEL SALADO", "sigla": "CL", "numero": "37", "planta": 3, "m2_construidos": 112}, "manual": {}}
    cat = c.resolver_piso(piso, tmp_path, log=lambda *a: None)
    assert cat["inmueble"]["rc"] == "1234501VK4713S0010AB"
    assert cat["seguro"] is True
    assert cat["edificio"]["plantas_max"] == 10
    assert cat["coordenadas"]["lat"] > 40


# ------------------------------------------------------------------ excel
def test_excel_y_vuelta(raiz):
    from openpyxl import load_workbook
    from pisoslib import excel, modelo
    out = excel.generar(log=lambda *a: None)
    wb = load_workbook(out)
    assert wb.sheetnames[:3] == ["Resumen", "Supuestos", "Pesos"]
    assert len(wb.sheetnames) == 3 + len(modelo.todos())
    ws = wb["Resumen"]
    cab = [c.value for c in ws[1]]
    for col in ("Precio", "€/m²", "ITP", "Cuota mensual", "Ingresos netos necesarios /mes", "Puntuación (0-10)"):
        assert col in cab
    # todo lo calculado son fórmulas
    fila = {cab[i]: c.value for i, c in enumerate(ws[2]) if cab[i]}
    assert str(fila["Cuota mensual"]).startswith("=") and "PMT" in fila["Cuota mensual"]
    assert str(fila["ITP"]).startswith("=")
    assert "TIN" in wb.defined_names and "BarriosRef" in wb.defined_names

    # edito en el Excel: ruido en Torres Miranda y el ahorro en Supuestos
    hoja = next(s for s in wb.worksheets if s["F1"].value == "torres-miranda-2-8d")
    for row in hoja.iter_rows():
        if row[5].value == "manual.ruido":
            row[1].value = 4
    for row in wb["Supuestos"].iter_rows():
        if row[5].value == "Ahorro":
            row[1].value = 280000
    wb.save(out)
    os.utime(out, (out.stat().st_mtime + 5, out.stat().st_mtime + 5))
    excel.generar(log=lambda *a: None)
    assert modelo.cargar("torres-miranda-2-8d")["manual"]["ruido"] == 4
    wb2 = load_workbook(out)
    v = [r[1].value for r in wb2["Supuestos"].iter_rows() if r[5].value == "Ahorro"][0]
    assert v == 280000
    # y el sol calculado del plano NO se convierte en dato manual
    assert modelo.cargar("torres-miranda-2-8d")["manual"]["sol_dic"] is None


def test_resumen_plano(raiz):
    from pisoslib import modelo
    r = modelo.resumen_plano(modelo.plano("torres-miranda-2-8d"))
    assert r["dormitorios"] == 3 and r["banos_plano"] == 1
    assert 60 < r["m2_utiles"] < 80


# ------------------------------------------------------------------ cli
def test_analiza_desde_html(raiz, capsys):
    from pisoslib import cli, modelo
    cli.main(["analiza", str(FIX / "idealista_ejemplo.html"), "--sin-fotos", "--sin-catastro", "--url",
              "https://www.idealista.com/inmueble/99999999/"])
    p = modelo.cargar("ejemplo-12-5")
    assert p["anuncio"]["precio"] == 535000
    assert p["historial_precio"][-1]["precio"] == 535000
    assert (raiz / "datos" / "ejemplo-12-5" / "anuncio" / "pagina.html").exists()
    assert (raiz / "comparativo.xlsx").exists()
    cli.main(["pon", "ejemplo", "manual.ruido=3", "anuncio.precio=520.000", "--sin-excel"])
    p = modelo.cargar("ejemplo-12-5")
    assert p["manual"]["ruido"] == 3 and p["anuncio"]["precio"] == 520000
    assert [h["precio"] for h in p["historial_precio"]] == [535000, 520000]


# ------------------------------------------------------------------ servidor del editor
def test_servidor_guarda_plano(raiz):
    from http.server import ThreadingHTTPServer
    from pisoslib import servidor
    srv = ThreadingHTTPServer(("127.0.0.1", 0), servidor.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/p/santa-maria-de-la-cabeza-4/"
    try:
        html = urllib.request.urlopen(base).read().decode()
        assert "api/plano" in html
        pl = json.load(urllib.request.urlopen(base + "api/plano"))
        assert pl["fondo"]["src"] == "plano/plano.jpg" and pl["muros"]
        img = urllib.request.urlopen(base + "plano/plano.jpg").read()
        assert img[:2] == b"\xff\xd8"
        pl["estancias"].append({"id": "eX", "name": "Hab. prueba", "x": 0, "y": 0, "w": 2, "h": 3})
        req = urllib.request.Request(base + "api/plano", data=json.dumps(pl).encode(), method="PUT",
                                     headers={"Content-Type": "application/json"})
        assert json.load(urllib.request.urlopen(req))["ok"]
        guardado = json.loads((raiz / "datos" / "santa-maria-de-la-cabeza-4" / "plano.json").read_text())
        assert guardado["estancias"][-1]["name"] == "Hab. prueba"
        assert (raiz / "datos" / "santa-maria-de-la-cabeza-4" / "plano.anterior.json").exists()
        # no sirve archivos fuera de la carpeta del piso
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "../torres-miranda-2-8d/piso.json")
    finally:
        srv.shutdown()
