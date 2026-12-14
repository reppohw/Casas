"""Utilidades comunes: rutas, JSON, normalización de texto."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

ROOT = Path(os.environ.get("PISOS_ROOT", Path(__file__).resolve().parent.parent))
DATOS = ROOT / "datos"
EDITOR = ROOT / "editor"
EXCEL = ROOT / "comparativo.xlsx"


def sin_acentos(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def slug(s: str) -> str:
    s = s.replace("º", "").replace("ª", "")
    s = sin_acentos(s).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return re.sub(r"-{2,}", "-", s)[:60] or "piso"


def leer_json(p: Path, defecto=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defecto


def escribir_json(p: Path, datos) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def hoy() -> str:
    return date.today().isoformat()


def ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def numero_es(s) -> float | None:
    """'545.000' -> 545000 ; '2,75' -> 2.75 ; '86' -> 86."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return s
    s = str(s).strip().replace("€", "").replace("m²", "").replace(" ", "").replace(" ", "")
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        return None
    return int(v) if v.is_integer() else v
