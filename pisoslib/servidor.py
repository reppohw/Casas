"""Servidor local del editor de planos (solo escucha en 127.0.0.1).

  /                      lista de pisos
  /p/<id>/               editor del piso
  /p/<id>/api/plano      GET / PUT plano.json
  /p/<id>/api/piso       datos para la cabecera
  /p/<id>/api/fondo      PUT imagen de fondo (arrastrada al editor)
  /p/<id>/<ruta>         archivos del piso (fotos, plano original)
"""
from __future__ import annotations

import json
import mimetypes
import re
import socket
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import modelo
from .util import EDITOR, escribir_json, leer_json, slug

IMG = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".pdf")


def plano_inicial(piso: dict) -> dict:
    """plano.json vacío para un piso nuevo, con el plano original de fondo si lo hay."""
    pl = {"version": 1, "titulo": piso.get("nombre"), "muros": [], "huecos": [], "ventanas": [],
          "estancias": [], "sol": {}, "propuestas": [], "notas": []}
    po = piso.get("plano_original")
    if po and Path(po).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        pl["fondo"] = {"src": po}
    return pl


def datos_cabecera(piso: dict) -> dict:
    a = piso["anuncio"]
    return {"id": piso["id"], "nombre": piso.get("nombre"), "precio": a.get("precio"),
            "m2": a.get("m2_construidos"), "anio": a.get("anio") or (piso.get("catastro", {}).get("inmueble") or {}).get("anio"),
            "hab": a.get("habitaciones"), "banos": a.get("banos")}


class H(BaseHTTPRequestHandler):
    server_version = "pisos/1"

    def log_message(self, fmt, *args):  # silencio salvo errores
        if args and str(args[1])[:1] in "45":
            super().log_message(fmt, *args)

    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _ruta(self):
        u = urlparse(self.path)
        return unquote(u.path), parse_qs(u.query)

    def _piso(self, path):
        m = re.match(r"^/p/([a-z0-9-]+)(/.*)?$", path)
        if not m:
            return None, None
        pid = m.group(1)
        if not (modelo.carpeta(pid) / "piso.json").exists():
            return None, None
        return pid, m.group(2)

    def do_GET(self):
        path, _q = self._ruta()
        if path in ("/", "/index.html"):
            return self._send(200, self._indice().encode("utf-8"), "text/html; charset=utf-8")
        pid, resto = self._piso(path)
        if not pid:
            return self._send(404, b"No encontrado", "text/plain")
        if resto is None:
            self.send_response(301)
            self.send_header("Location", f"/p/{pid}/")
            self.end_headers()
            return
        if resto in ("/", "/index.html"):
            return self._send(200, (EDITOR / "plano.html").read_bytes(), "text/html; charset=utf-8")
        if resto == "/api/plano":
            pl = modelo.plano(pid)
            if pl is None:
                pl = plano_inicial(modelo.cargar(pid))
            return self._json(pl)
        if resto == "/api/piso":
            return self._json(datos_cabecera(modelo.cargar(pid)))
        # archivos del piso
        base = modelo.carpeta(pid).resolve()
        f = (base / resto.lstrip("/")).resolve()
        if base not in f.parents or not f.is_file() or f.suffix.lower() not in IMG:
            return self._send(404, b"No encontrado", "text/plain")
        return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def _cuerpo(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 40_000_000:
            raise ValueError("demasiado grande")
        return self.rfile.read(n)

    def do_PUT(self):
        path, q = self._ruta()
        pid, resto = self._piso(path)
        if not pid:
            return self._send(404, b"No encontrado", "text/plain")
        # solo peticiones de la propia página
        origen = self.headers.get("Origin")
        if origen and not re.match(r"^http://(127\.0\.0\.1|localhost):\d+$", origen):
            return self._send(403, b"Origen no permitido", "text/plain")
        try:
            cuerpo = self._cuerpo()
        except ValueError:
            return self._send(413, b"Demasiado grande", "text/plain")
        if resto == "/api/plano":
            try:
                pl = json.loads(cuerpo)
                assert isinstance(pl, dict) and isinstance(pl.get("muros", []), list)
            except Exception:  # noqa: BLE001
                return self._send(400, b"JSON no valido", "text/plain")
            d = modelo.carpeta(pid)
            prev = d / "plano.json"
            if prev.exists():  # copia de seguridad de la versión anterior
                (d / "plano.anterior.json").write_bytes(prev.read_bytes())
            escribir_json(prev, pl)
            return self._json({"ok": True})
        if resto == "/api/fondo":
            nombre = (q.get("nombre") or ["plano.jpg"])[0]
            ext = Path(nombre).suffix.lower()
            if ext not in IMG[:-2]:
                return self._send(400, b"Formato no admitido", "text/plain")
            rel = f"plano/{slug(Path(nombre).stem)}{ext}"
            dest = modelo.carpeta(pid) / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(cuerpo)
            piso = modelo.cargar(pid)
            if not piso.get("plano_original"):
                piso["plano_original"] = rel
                modelo.guardar(piso)
            return self._json({"src": rel})
        return self._send(404, b"No encontrado", "text/plain")

    def _indice(self) -> str:
        filas = []
        for p in modelo.todos():
            pl = leer_json(modelo.carpeta(p["id"]) / "plano.json") or {}
            r = modelo.resumen_plano(pl)
            estado = (f"{r['m2_utiles']} m² útiles · {len(pl.get('propuestas', []))} propuestas" if r
                      else ("plano de fondo sin calcar" if p.get("plano_original") else "sin plano"))
            filas.append(f'<li><a href="/p/{p["id"]}/">{_e(p.get("nombre") or p["id"])}</a> <span>{_e(estado)}</span></li>')
        return ("<!doctype html><meta charset=utf-8><title>Pisos · planos</title>"
                "<style>body{font:17px/1.5 system-ui;margin:40px auto;max-width:720px;padding:0 16px}"
                "li{margin:8px 0}span{color:#777;font-size:14px;margin-left:8px}</style>"
                "<h1>Planos de los pisos</h1><ul>" + "".join(filas) + "</ul>"
                "<p style='color:#777'>Cada cambio se guarda en datos/&lt;piso&gt;/plano.json. Cierra con Ctrl+C en el Terminal.</p>")


def _e(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def _puerto_libre(p: int) -> int:
    for q in range(p, p + 30):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", q)) != 0:
                return q
    raise SystemExit("No encuentro un puerto libre")


def servir(pid: str | None = None, puerto: int = 8765, abrir: bool = True):
    puerto = _puerto_libre(puerto)
    srv = ThreadingHTTPServer(("127.0.0.1", puerto), H)
    url = f"http://127.0.0.1:{puerto}/" + (f"p/{pid}/" if pid else "")
    print(f"Editor de planos en {url}\nLos cambios se guardan solos. Para cerrarlo: Ctrl+C")
    if abrir:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEditor cerrado.")
    finally:
        srv.server_close()
